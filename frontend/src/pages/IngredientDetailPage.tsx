import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useIngredient, useUnits } from '../api/ingredients'
import LoadError from '../components/LoadError'
import PriceHistory from '../components/PriceHistory'
import { priceSentence } from '../lib/priceText'

// One ingredient: its current price and its whole price history. This page fetches; the
// components below only show.
export default function IngredientDetailPage() {
  const { t, i18n } = useTranslation()
  const { venueId = '', ingredientId = '' } = useParams()
  const ingredient = useIngredient(venueId, ingredientId)
  const units = useUnits()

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
      <h2>
        {data.name}
        {data.archived && <span> ({t('ingredients.archivedTag')})</span>}
      </h2>
      <p>{t(`ingredients.kind.${data.unit_family}`)}</p>
      <p>
        <strong>{t('ingredients.nowLabel')}: </strong>
        {data.current_price
          ? priceSentence(data.current_price.shown, t, i18n.language)
          : t('ingredients.noPrice')}
      </p>
      <h3 id="history-heading" tabIndex={-1}>
        {t('ingredients.historyTitle')}
      </h3>
      <PriceHistory prices={data.prices} currentId={data.current_price?.id ?? null} />
    </section>
  )
}
