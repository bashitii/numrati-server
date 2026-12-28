/**
 * Calculates the market value and the risk score of the plates people sell:
 *
 *   npm run update-market
 *
 * Start the price model first. The asking price stays the same.
 */
import { pool } from '../db/pool.js'
import { updateMarketValues } from '../services/marketValue.js'
import { modelEstimate } from '../services/priceModel.js'

if (await modelEstimate('22-1234')) {
  const count = await updateMarketValues()
  console.log(`Done. Updated ${count} plates.`)
} else {
  console.log('The price model is not running. Start it first, nothing was changed.')
}
await pool.end()
