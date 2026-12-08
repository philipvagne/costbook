export type Field = 'name' | 'price' | 'packs' | 'size' | 'unit' | 'date'

// Which form field an API error code is about. A code that is not about one field (a lost
// connection, a refused request) gives null and is shown at the top of the form instead.
// "invalid_amount" means the numbers together give an unusable price per unit, so the price
// field is where to start looking.
export function fieldOfError(code: string): Field | null {
  switch (code) {
    case 'invalid_ingredient_name':
    case 'duplicate_ingredient_name':
      return 'name'
    case 'invalid_price':
    case 'invalid_amount':
      return 'price'
    case 'invalid_packs':
      return 'packs'
    case 'invalid_pack_size':
      return 'size'
    case 'unit_not_in_family':
      return 'unit'
    case 'invalid_date':
    case 'date_in_future':
      return 'date'
    default:
      return null
  }
}
