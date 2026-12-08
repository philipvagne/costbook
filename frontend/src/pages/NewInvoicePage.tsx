import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useCreateIngredient, useIngredients, useUnits } from '../api/ingredients'
import { useCheckInvoice, useSaveInvoice } from '../api/invoices'
import { useSettings } from '../api/settings'
import { useSuggest } from '../api/matches'
import InvoiceReview from '../components/InvoiceReview'
import LoadError from '../components/LoadError'
import { stockholmToday } from '../lib/format'

// Type in a new invoice. This page fetches (ingredients, units) and owns the requests; the form
// only fills in. "New ingredient" is a second form beside the invoice (a form cannot sit inside
// another), and it refreshes the picker when an ingredient is saved.
export default function NewInvoicePage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams()
  const ingredients = useIngredients(venueId, true) // archived too, to warn about a name taken
  const units = useUnits()
  const settings = useSettings(venueId)
  const check = useCheckInvoice(venueId)
  const save = useSaveInvoice(venueId)
  const suggest = useSuggest(venueId)
  const createIngredient = useCreateIngredient(venueId)
  const [today] = useState(() => stockholmToday())

  const error = ingredients.error ?? units.error ?? settings.error
  if (error) {
    return (
      <LoadError
        error={error}
        retry={() => {
          void ingredients.refetch()
          void units.refetch()
          void settings.refetch()
        }}
      />
    )
  }
  if (!ingredients.data || !units.data || !settings.data)
    return <p role="status">{t('invoices.loading')}</p>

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
        createIngredient={createIngredient}
        autoAdd={settings.data.auto_add_ingredients}
        ingredients={ingredients.data}
        units={units.data}
        today={today}
      />
    </section>
  )
}
