/**
 * Tiny Homes configurator helpers (Dec 14, 2026 update).
 * Pure functions mirroring the backend TinyHomeQuoteService rules so the
 * React UI can validate and price a configuration before the REST call;
 * the server quote still governs. Money is summed in integer cents.
 * Synthetic demo data only.
 */
export const TINY_HOME_MODELS = [
  { id: 'studio-240', name: 'Studio 240', squareFeet: 240, basePrice: 68500 },
  { id: 'loft-320', name: 'Loft 320', squareFeet: 320, basePrice: 84250 },
  { id: 'family-400', name: 'Family 400', squareFeet: 400, basePrice: 99750 },
];

export const TINY_HOME_OPTIONS = [
  { id: 'solar-package', name: 'Solar package', price: 8900 },
  { id: 'off-grid-water', name: 'Off-grid water', price: 4200 },
  { id: 'deck', name: 'Deck', price: 3650.5, requiresFoundation: 'permanent' },
  { id: 'loft-stairs', name: 'Loft stairs', price: 1275.25 },
  { id: 'winter-insulation', name: 'Winter insulation', price: 2980 },
];

export function validateTinyHomeConfig({ modelId, optionIds = [], foundation }) {
  const errors = [];
  if (!TINY_HOME_MODELS.some((m) => m.id === modelId)) errors.push('Choose a tiny home model.');
  if (!['permanent', 'trailer'].includes(foundation)) {
    errors.push('Choose a permanent or trailer foundation.');
  }
  if (new Set(optionIds).size !== optionIds.length) errors.push('Remove duplicate options.');
  for (const id of optionIds) {
    const option = TINY_HOME_OPTIONS.find((o) => o.id === id);
    if (!option) { errors.push(`Unknown option: ${id}.`); continue; }
    if (option.requiresFoundation && option.requiresFoundation !== foundation) {
      errors.push(`${option.name} requires a ${option.requiresFoundation} foundation.`);
    }
  }
  return errors;
}

export function tinyHomeSubtotalCents(modelId, optionIds = []) {
  const model = TINY_HOME_MODELS.find((m) => m.id === modelId);
  if (!model) return 0;
  let cents = Math.round(model.basePrice * 100);
  for (const id of optionIds) {
    const option = TINY_HOME_OPTIONS.find((o) => o.id === id);
    if (option) cents += Math.round(option.price * 100);
  }
  return cents;
}

export function deliveryEstimateCents(distanceMiles) {
  const miles = Math.max(0, Math.floor(distanceMiles) || 0);
  return Math.max(75000, miles * 450);
}

export function tinyHomeQuote({ modelId, optionIds = [], foundation, distanceMiles = 0 }) {
  const errors = validateTinyHomeConfig({ modelId, optionIds, foundation });
  if (errors.length) return { errors };
  const subtotalCents = tinyHomeSubtotalCents(modelId, optionIds);
  const deliveryCents = deliveryEstimateCents(distanceMiles);
  return {
    errors: [],
    subtotal: subtotalCents / 100,
    deliveryEstimate: deliveryCents / 100,
    total: (subtotalCents + deliveryCents) / 100,
  };
}
