import { query } from '../db/pool.js'
import type { Category } from './estimate.js'
import { modelEstimate } from './priceModel.js'
import { computeListingRisk } from './risk.js'

interface OwnedPlate {
  id: string
  sellerId: string
  code: string
  category: Category
  price: number
  marketValue: number | null
  riskScore: number
}

/**
 * Calculates the market value (from the price model) and the risk score of every plate people sell.
 * The asking price does not change. DVLD plates are skipped because they have an official price.
 */
export async function updateMarketValues() {
  const plates = await query<OwnedPlate>(
    `select id, seller_id as "sellerId", code, category, price, estimated_value as "marketValue", risk_score as "riskScore"
     from plates where ownership = 'owned' order by code`,
  )

  for (const plate of plates) {
    const model = await modelEstimate(plate.code)
    // If the model is off, the saved market value stays as it is
    const marketValue = model ? model.fair : plate.marketValue
    const risk = await computeListingRisk({
      sellerId: plate.sellerId, code: plate.code, category: plate.category, price: plate.price,
      estimate: marketValue, model, excludePlateId: plate.id,
    })
    await query('update plates set estimated_value = $2, risk_score = $3, risk_flags = $4 where id = $1', [
      plate.id, marketValue, risk.score, risk.flags,
    ])
    console.log(`  ${plate.code}: market value ${plate.marketValue ?? '-'} -> ${marketValue ?? '-'}, risk ${plate.riskScore} -> ${risk.score} ${risk.flags.join(', ')}`)
  }
  return plates.length
}
