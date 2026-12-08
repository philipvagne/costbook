import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useCreateIngredient, useIngredients, useUnits } from '../api/ingredients'
import { useCheckInvoice, useSaveInvoice } from '../api/invoices'
import { useSuggest } from '../api/matches'
import IngredientForm from '../components/IngredientForm'
import InvoiceReview from '../components/InvoiceReview'
import LoadError from '../components/LoadError'
import { stockholmToday } from '../lib/format'

// Type in a new invoice. This page fetches (ingredients, units) and owns the requests; the form
// only fills in. "New ingredient" is a second form beside the invoice (a form cannot sit inside
// another), and it refreshes the picker when an ingredient is saved.
export default function NewInvoicePage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams()
  const ingredients = useIngredients(venueId)
  const units = useUnits()
  const check = useCheckInvoice(venueId)
  const save = useSaveInvoice(venueId)
  const suggest = useSuggest(venueId)
  const createIngredient = useCreateIngredient(venueId)
  const [today] = useState(() => stockholmToday())
  const [creating, setCreating] = useState(false)

  const error = ingredients.error ?? units.error
  if (error) {
    return (
      <LoadError
        error={error}
        retry={() => {
          void ingredients.refetch()
          void units.refetch()
        }}
      />
    )
  }
  if (!ingredients.data || !units.data) return <p role="status">{t('invoices.loading')}</p>

  return (
    <section>
      <p>
        <Link to={`/v/${venueId}/invoices`}>{t('invoices.back')}</Link>
      </p>
      <h2>{t('invoices.newTitle')}</h2>
      <p>{t('invoices.draftNotice')}</p>
      <p>{t('invoices.limits')}</p>
      <InvoiceReview
        venueId={venueId}
        check={check}
        save={save}
        suggest={suggest}
        ingredients={ingredients.data}
        units={units.data}
        today={today}
      />
      <h3>{t('invoices.missingTitle')}</h3>
      <button type="button" aria-expanded={creating} onClick={() => setCreating(!creating)}>
        {creating ? t('invoices.closeNewIngredient') : t('invoices.newIngredient')}
      </button>
      {creating && <IngredientForm create={createIngredient} units={units.data} today={today} />}
    </section>
  )
}
