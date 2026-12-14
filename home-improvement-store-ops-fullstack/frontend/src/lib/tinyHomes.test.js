import { describe, expect, it } from 'vitest';
import {
  deliveryEstimateCents, tinyHomeQuote, tinyHomeSubtotalCents, validateTinyHomeConfig,
} from './tinyHomes.js';

describe('tinyHomes configurator', () => {
  it('prices a base model with minimum delivery', () => {
    expect(tinyHomeQuote({ modelId: 'studio-240', foundation: 'trailer', distanceMiles: 10 }))
      .toEqual({ errors: [], subtotal: 68500, deliveryEstimate: 750, total: 69250 });
  });
  it('prices options cent-exact, matching the backend service', () => {
    expect(tinyHomeSubtotalCents('loft-320', ['deck', 'loft-stairs'])).toBe(8917575);
    expect(tinyHomeQuote({
      modelId: 'loft-320', optionIds: ['deck', 'loft-stairs'],
      foundation: 'permanent', distanceMiles: 200,
    }).total).toBe(90075.75);
  });
  it('rejects a deck on a trailer foundation', () => {
    expect(validateTinyHomeConfig({
      modelId: 'studio-240', optionIds: ['deck'], foundation: 'trailer',
    })).toEqual(['Deck requires a permanent foundation.']);
  });
  it('rejects unknown model, unknown and duplicate options', () => {
    const errors = validateTinyHomeConfig({
      modelId: 'nope', optionIds: ['solar-package', 'solar-package', 'nope'],
      foundation: 'trailer',
    });
    expect(errors).toHaveLength(3);
  });
  it('delivery estimate is $4.50/mile with a $750 floor', () => {
    expect(deliveryEstimateCents(0)).toBe(75000);
    expect(deliveryEstimateCents(200)).toBe(90000);
    expect(deliveryEstimateCents(-5)).toBe(75000);
  });
  it('returns errors instead of a quote for invalid configs', () => {
    expect(tinyHomeQuote({ modelId: 'studio-240', foundation: 'floating' }).errors)
      .toEqual(['Choose a permanent or trailer foundation.']);
  });
});
