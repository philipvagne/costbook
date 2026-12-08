import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useState } from 'react'
import {
  useAddPrice,
  useChangeIngredient,
  useDeletePrice,
  useIngredient,
  useUnits,
} from '../api/ingredients'
import AddPriceForm from '../components/AddPriceForm'
import IngredientHeader from '../components/IngredientHeader'
import LoadError from '../components/LoadError'
import PriceHistory from '../components/PriceHistory'
import { stockholmToday } from '../lib/format'
import { priceSentence } from '../lib/priceText'
import type { Family } from '../lib/units'

// One ingredient: its current price and its whole price history. This page fetches; the
// components below only show.
export default function IngredientDetailPage() {
  const { t, i18n } = useTranslation()
  const { venueId = '', ingredientId = '' } = useParams()
  const ingredient = useIngredient(venueId, ingredientId)
  const units = useUnits()
  const addPrice = useAddPrice(venueId, ingredientId)
  const change = useChangeIngredient(venueId, ingredientId)
  const removePrice = useDeletePrice(venueId, ingredientId)
  const [today] = useState(() => stockholmToday()) // fixed while the page is open

  const error = ingredient.error ?? units.error
  if (error) {
    return (
      <LoadError
        error={error}
        retry={() => {
          void ingredient.refetch()
          void units.refetch()
        }}
      />
    )
  }
  if (!ingredient.data || !units.data) return <p role="status">{t('ingredients.loading')}</p>
  const data = ingredient.data

  // The back link keeps the "show archived" switch on when this ingredient is archived, so the
  // list shows it again.
  const back = `/v/${venueId}/ingredients${data.archived ? '?archived=1' : ''}`
  return (
    <section>
      <p>
        <Link to={back}>{t('ingredients.backToList')}</Link>
      </p>
      <IngredientHeader key={data.id} ingredient={data} change={change} />
      {data.made_from_invoice_id && (
        <p>
          <Link to={`/v/${venueId}/invoices/${data.made_from_invoice_id}`}>
            {t('ingredients.madeFrom')}
          </Link>
        </p>
      )}
      <p>
        <strong>{t('ingredients.nowLabel')}: </strong>
        {data.current_price
          ? priceSentence(data.current_price.shown, t, i18n.language)
          : t('ingredients.noPrice')}
      </p>
      <AddPriceForm
        key={data.id}
        add={addPrice}
        family={data.unit_family as Family}
        units={units.data}
        today={today}
        locked={data.archived}
      />
      <h3 id="history-heading" tabIndex={-1}>
        {t('ingredients.historyTitle')}
      </h3>
      <PriceHistory
        prices={data.prices}
        currentId={data.current_price?.id ?? null}
        remove={removePrice}
      />
    </section>
  )
}
