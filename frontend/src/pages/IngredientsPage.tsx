import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useIngredients } from '../api/ingredients'
import IngredientList from '../components/IngredientList'
import LoadError from '../components/LoadError'

// The ingredients of one venue. This page fetches; the components below only show.
export default function IngredientsPage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams()
  const { data, isPending, error, refetch } = useIngredients(venueId)

  if (isPending) return <p role="status">{t('ingredients.loading')}</p>
  if (error) return <LoadError error={error} retry={() => refetch()} />

  return (
    <section>
      <p>
        <Link to={`/v/${venueId}`}>{t('ingredients.back')}</Link>
      </p>
      <h2>{t('ingredients.title')}</h2>
      {data.length === 0 ? <p>{t('ingredients.empty')}</p> : <IngredientList ingredients={data} />}
    </section>
  )
}
