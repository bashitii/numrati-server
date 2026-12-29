import { Router } from 'express'
import { z } from 'zod'
import { type Db, pool, query, queryOne, transaction } from '../db/pool.js'
import { badRequest, conflict, forbidden, notFound } from '../lib/errors.js'
import { BUCKETS } from '../lib/supabase.js'
import { currentUser, requireAdmin, requireAuth } from '../middleware/auth.js'
import { parseBody, parseParams, parseQuery } from '../middleware/validate.js'
import { logAdminAction } from '../services/audit.js'
import { notify } from '../services/notifications.js'
import { closeOpenRequests } from '../services/plates.js'
import { saveFile, signedUrl, upload } from '../services/storage.js'

/**
 * Escrow payments ("Buy safely").
 * The buyer pays, Numrati holds the money, and the seller gets it only after an admin checks
 * the new ownership document from DVLD. Phase 1: the payment is simulated (no real money).
 */
export const escrowRouter = Router()
export const escrowAdminRouter = Router()
escrowRouter.use(requireAuth)
escrowAdminRouter.use(requireAuth, requireAdmin)

// The buyer pays this fee on top of the price. The seller gets the full price.
const FEE_PERCENT = 0.5
const idParam = z.object({ id: z.guid() })

const ESCROW_SELECT = `
  select e.id, e.plate_id as "plateId", p.code as "plateCode", e.amount, e.fee,
         (e.amount - e.fee) as "sellerAmount", e.payment_method as "paymentMethod", e.status,
         e.buyer_id as "buyerId", b.full_name as "buyerName",
         e.seller_id as "sellerId", s.full_name as "sellerName",
         e.document_note as "documentNote", e.admin_note as "adminNote",
         e.deadline_at as "deadlineAt", e.paid_at as "paidAt", e.document_at as "documentAt",
         e.closed_at as "closedAt", e.document_path
  from escrow_payments e
  join plates p on p.id = e.plate_id
  join profiles b on b.id = e.buyer_id
  join profiles s on s.id = e.seller_id`

/** Turn the private document path into a short-lived link */
async function withDocument<T extends { document_path: string | null }>(row: T) {
  const { document_path, ...rest } = row
  return { ...rest, documentUrl: await signedUrl(BUCKETS.ownership, document_path) }
}

/** Payments still "held" after the deadline are refunded to the buyer automatically */
async function refundOverdue(db: Db = pool) {
  const rows = await query(
    `update escrow_payments set status = 'refunded', closed_at = now(), admin_note = 'Deadline passed, refunded automatically'
     where status = 'held' and deadline_at < now()
     returning id, plate_id, buyer_id, seller_id`,
    [],
    db,
  )
  for (const row of rows) {
    const plate = await queryOne<{ code: string }>('select code from plates where id = $1', [row.plate_id], db)
    for (const userId of [row.buyer_id, row.seller_id]) {
      await notify(userId, 'escrow_update', { escrow_id: row.id, plate_id: row.plate_id, code: plate?.code, status: 'refunded' }, db)
    }
  }
}

// POST /api/escrow  { plateId, paymentMethod }  Buyer pays, the money is held
escrowRouter.post('/', async (req, res) => {
  const user = currentUser(req)
  if (user.verificationStatus !== 'verified') throw forbidden('ID verification is required before you can buy')
  const body = parseBody(req, z.object({ plateId: z.guid(), paymentMethod: z.enum(['card', 'cliq']).default('card') }))
  await refundOverdue()

  const result = await transaction(async (db) => {
    const plate = await queryOne(
      `select id, code, price, seller_id, ownership from plates where id = $1 and status = 'active' for update`,
      [body.plateId],
      db,
    )
    if (!plate) throw notFound('This plate is not available')
    if (plate.ownership === 'dvld') throw badRequest('This plate is sold by DVLD. You can buy it directly at DVLD.')
    if (plate.seller_id === user.id) throw badRequest('This is your own listing')
    const open = await queryOne(`select 1 from escrow_payments where plate_id = $1 and status in ('held', 'under_review')`, [plate.id], db)
    if (open) throw conflict('Someone already paid for this plate')

    // amount = everything the buyer paid (price + fee), so a refund gives back the fee too
    const fee = Math.round((plate.price * FEE_PERCENT) / 100)
    const amount = plate.price + fee
    const escrow = await queryOne<{ id: string }>(
      `insert into escrow_payments (plate_id, buyer_id, seller_id, amount, fee, payment_method)
       values ($1, $2, $3, $4, $5, $6) returning id`,
      [plate.id, user.id, plate.seller_id, amount, fee, body.paymentMethod],
      db,
    )
    await notify(
      plate.seller_id,
      'escrow_update',
      { escrow_id: escrow!.id, plate_id: plate.id, code: plate.code, status: 'held', amount: plate.price, buyer_name: user.fullName },
      db,
    )
    return { id: escrow!.id }
  })
  res.status(201).json(result)
})

// GET /api/escrow?as=buyer|seller
escrowRouter.get('/', async (req, res) => {
  const user = currentUser(req)
  const { as } = parseQuery(req, z.object({ as: z.enum(['buyer', 'seller']).default('buyer') }))
  await refundOverdue()
  const rows = await query(`${ESCROW_SELECT} where e.${as === 'buyer' ? 'buyer_id' : 'seller_id'} = $1 order by e.created_at desc`, [user.id])
  res.json({ items: rows.map(({ document_path, ...row }) => row) })
})

// GET /api/escrow/plate/:id  The open payment on a plate (so the page can show "Reserved")
escrowRouter.get('/plate/:id', async (req, res) => {
  const user = currentUser(req)
  const { id } = parseParams(req, idParam)
  await refundOverdue()
  const row = await queryOne(
    `select id, buyer_id as "buyerId", status from escrow_payments where plate_id = $1 and status in ('held', 'under_review')`,
    [id],
  )
  res.json({ reserved: Boolean(row), mine: row ? row.buyerId === user.id : false, escrowId: row && row.buyerId === user.id ? row.id : null })
})

// GET /api/escrow/:id  Buyer, seller or admin
escrowRouter.get('/:id', async (req, res) => {
  const user = currentUser(req)
  const { id } = parseParams(req, idParam)
  await refundOverdue()
  const row = await queryOne(`${ESCROW_SELECT} where e.id = $1`, [id])
  if (!row) throw notFound('Payment not found')
  if (row.buyerId !== user.id && row.sellerId !== user.id && user.role !== 'admin') throw notFound('Payment not found')
  res.json(await withDocument(row as any))
})

// POST /api/escrow/:id/document  multipart "document" (+ "note")  Buyer or seller uploads the new ownership paper
escrowRouter.post('/:id/document', upload.single('document'), async (req, res) => {
  const user = currentUser(req)
  const { id } = parseParams(req, idParam)
  const body = parseBody(req, z.object({ note: z.string().trim().max(500).optional() }))
  if (!req.file) throw badRequest('Choose a photo or PDF of the ownership document')
  await refundOverdue()

  const escrow = await queryOne(`select * from escrow_payments where id = $1`, [id])
  if (!escrow || (escrow.buyer_id !== user.id && escrow.seller_id !== user.id)) throw notFound('Payment not found')
  if (escrow.status !== 'held') throw conflict('A document was already sent, or this payment is closed')

  const path = await saveFile(BUCKETS.ownership, user.id, req.file)
  await transaction(async (db) => {
    await query(
      `update escrow_payments set status = 'under_review', document_path = $2, document_uploaded_by = $3,
              document_note = $4, document_at = now()
       where id = $1`,
      [id, path, user.id, body.note || null],
      db,
    )
    const plate = await queryOne<{ code: string }>('select code from plates where id = $1', [escrow.plate_id], db)
    const other = user.id === escrow.buyer_id ? escrow.seller_id : escrow.buyer_id
    await notify(other, 'escrow_update', { escrow_id: id, plate_id: escrow.plate_id, code: plate?.code, status: 'under_review' }, db)
  })
  res.json({ status: 'under_review' })
})

// ---------------------------------------------------------------------------
// Admin: /api/admin/escrow
// ---------------------------------------------------------------------------
escrowAdminRouter.get('/', async (req, res) => {
  const { status } = parseQuery(
    req,
    z.object({ status: z.enum(['open', 'held', 'under_review', 'released', 'refunded', 'all']).default('open') }),
  )
  await refundOverdue()
  const where =
    status === 'all' ? '' : status === 'open' ? `where e.status in ('held', 'under_review')` : `where e.status = '${status}'`
  const rows = await query(`${ESCROW_SELECT} ${where} order by (e.status = 'under_review') desc, e.created_at desc limit 200`)
  const totals = await queryOne(
    `select coalesce(sum(amount) filter (where status in ('held', 'under_review')), 0)::int as "heldAmount",
            count(*) filter (where status = 'under_review')::int as "toReview",
            count(*) filter (where status = 'released' and closed_at >= date_trunc('month', now()))::int as "releasedThisMonth",
            count(*) filter (where status = 'refunded' and closed_at >= date_trunc('month', now()))::int as "refundedThisMonth"
     from escrow_payments`,
  )
  res.json({ items: await Promise.all(rows.map((row) => withDocument(row as any))), totals })
})

// POST /api/admin/escrow/:id/release | /refund  { note }  (the note is required to refund)
escrowAdminRouter.post('/:id/:decision', async (req, res) => {
  const admin = currentUser(req)
  const { id, decision } = parseParams(req, idParam.extend({ decision: z.enum(['release', 'refund']) }))
  const body = parseBody(req, z.object({ note: z.string().trim().max(500).optional() }))
  const release = decision === 'release'
  if (!release && !body.note) throw badRequest('Please write the reason, the buyer and the seller will see it')

  await transaction(async (db) => {
    const escrow = await queryOne(
      `update escrow_payments set status = $2, admin_note = $3, reviewed_by = $4, closed_at = now()
       where id = $1 and status in ${release ? `('under_review')` : `('held', 'under_review')`}
       returning *`,
      [id, release ? 'released' : 'refunded', body.note || null, admin.id],
      db,
    )
    if (!escrow) throw notFound(release ? 'Only payments with an uploaded document can be released' : 'Payment not found or already closed')

    // The plate now belongs to the buyer: the listing is closed as sold
    if (release) {
      await query(`update plates set status = 'sold', sold_at = now(), featured = false, updated_at = now() where id = $1`, [escrow.plate_id], db)
      await closeOpenRequests(escrow.plate_id, 'sold', db)
    }
    const plate = await queryOne<{ code: string }>('select code from plates where id = $1', [escrow.plate_id], db)
    for (const userId of [escrow.buyer_id, escrow.seller_id]) {
      await notify(userId, 'escrow_update', { escrow_id: id, plate_id: escrow.plate_id, code: plate?.code, status: escrow.status, reason: release ? null : body.note }, db)
    }
    await logAdminAction(admin.id, `escrow_${decision}`, 'escrow', id, { amount: escrow.amount, note: body.note }, db)
  })
  res.json({ status: release ? 'released' : 'refunded' })
})
