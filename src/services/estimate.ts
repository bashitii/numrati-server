export const CATEGORIES = ['special', 'exclusive', 'sequential', 'repeated', 'regular'] as const
export const GOVERNORATES = [
  'amman', 'irbid', 'zarqa', 'aqaba', 'balqa', 'karak', 'madaba', 'mafraq', 'jerash', 'ajloun', 'tafilah', 'maan',
] as const
export type Category = (typeof CATEGORIES)[number]
export type Governorate = (typeof GOVERNORATES)[number]

import { HttpError } from '../lib/errors.js'
import { modelEstimate } from './priceModel.js'

export const ML_MODEL_VERSION = 'price-model-v1'

export interface EstimateInput {
  code: string
  category: Category
  governorate: Governorate
}

/** Pattern traits the price depends on, read from the plate number itself */
export function detectTraits(code: string) {
  const number = code.split('-')[1] ?? code.replace(/\D/g, '')
  // A sequence goes up (1234) or down (4321). It can be the full number,
  // or 4 digits inside a longer one (43211 has 4321 in it).
  const length = Math.min(number.length, 4)
  const isSequence = length > 2 && [...number].some((_, i) => {
    const part = number.slice(i, i + length)
    return part.length === length && ('0123456789'.includes(part) || '9876543210'.includes(part))
  })
  return {
    sequential: isSequence,
    repeated: number.length > 1 && new Set(number).size <= 2,
    short: number.length > 0 && number.length <= 3,
  }
}

/**
 * Price estimate from Numrati's trained price model.
 * If the model is not running we say so. We never show a made-up price.
 */
export async function estimatePrice(input: EstimateInput) {
  const model = await modelEstimate(input.code)
  if (!model) throw new HttpError(503, 'The price is not available right now. Please try again later.')

  const traits = detectTraits(input.code)
  return {
    input: { ...input, ...traits },
    traits,
    suggested: model.fair,
    low: model.low,
    high: model.high,
    confidenceLevel: model.confidenceLevel,
    similarCount: model.similarCount,
    similarPlates: model.similarPlates,
    priceLevel: model.priceLevel,
    reasons: model.reasons,
    modelVersion: ML_MODEL_VERSION,
  }
}
