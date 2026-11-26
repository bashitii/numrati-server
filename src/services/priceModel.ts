// Numrati's trained price model (a separate Python API, see the "ML for Numrit" project).
// GET /estimate?plate=10-77777 -> { fair_price_jod, range_jod, reasons, confidence, similar_plates, price_level_pct }
// If the API is not set or does not answer, this returns null and the rule-based estimate is used.
import { env } from '../config/env.js'

export interface ModelEstimate {
  fair: number
  low: number
  high: number
  reasons: string[]
  /** how much real data backs the price: based on how many similar plates the model learned from */
  confidenceLevel: 'low' | 'medium' | 'high'
  similarCount: number
  similarPlates: { code: string; price: number }[]
  /** % of all known plates cheaper than this one (0-100) */
  priceLevel: number | null
}

interface ApiAnswer {
  fair_price_jod?: number
  range_jod?: [number, number]
  reasons?: string[]
  confidence?: 'low' | 'medium' | 'high'
  similar_plates_count?: number
  similar_plates?: { plate: string; price_jod: number }[]
  price_level_pct?: number
}

let warned = false

export async function modelEstimate(code: string): Promise<ModelEstimate | null> {
  if (!env.ML_API_URL) return null
  try {
    const url = `${env.ML_API_URL.replace(/\/$/, '')}/estimate?plate=${encodeURIComponent(code)}`
    const res = await fetch(url, {
      headers: env.ML_API_KEY ? { 'X-API-Key': env.ML_API_KEY } : {},
      // Never keep the user waiting long for the model
      signal: AbortSignal.timeout(4000),
    })
    if (!res.ok) throw new Error(`price model answered ${res.status}`)
    const data = (await res.json()) as ApiAnswer
    if (!data.fair_price_jod || !data.range_jod) throw new Error('price model sent an unexpected answer')
    warned = false
    return {
      fair: data.fair_price_jod,
      low: data.range_jod[0],
      high: data.range_jod[1],
      reasons: data.reasons ?? [],
      confidenceLevel: data.confidence ?? 'low',
      similarCount: data.similar_plates_count ?? 0,
      similarPlates: (data.similar_plates ?? []).map((p) => ({ code: p.plate, price: p.price_jod })),
      priceLevel: data.price_level_pct ?? null,
    }
  } catch (err) {
    // Log once, not on every request, while the model API is down
    if (!warned) console.warn('Price model not available, using the rule-based estimate:', err instanceof Error ? err.message : err)
    warned = true
    return null
  }
}
