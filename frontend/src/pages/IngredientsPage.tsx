import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useState } from 'react'
import { useCreateIngredient, useIngredients, useUnits } from '../api/ingredients'
import IngredientForm from '../components/IngredientForm'
import { stockholmToday } from '../lib/format'
import IngredientList from '../components/IngredientList'
import LoadError from '../components/LoadError'

// The ingredients of one venue. This page fetches; the components below only show.
export default function IngredientsPage() {
  const { t } = useTranslation()
  const { venueId = '' } = useParams()
  // "Show archived" lives in the address (?archived=1), so a link or the back button keeps it.
  const [params, setParams] = useSearchParams()
  const showArchived = params.get('archived') === '1'
  const list = useIngredients(venueId, showArchived)
  const units = useUnits()
  const create = useCreateIngredient(venueId)
  const [today] = useState(() => stockholmToday()) // fixed while the page is open
  const [formOpen, setFormOpen] = useState<boolean | null>(null) // null: not chosen yet

  const error = list.error ?? units.error
  if (error) {
    return (
      <LoadError
        error={error}
        retry={() => {
          void list.refetch()
          void units.refetch()
        }}
      />
    )
  }
  if (!list.data || !units.data) return <p role="status">{t('ingredients.loading')}</p>
  const data = list.data
  // Once something was saved the form stays open (for the next one), even though the list is
  // no longer empty. (Setting state while drawing, guarded like this, is the React way to react
  // to a change in what we were given.)
  if (create.isSuccess && formOpen === null) setFormOpen(true)
  // With no ingredients yet the form is open at once; otherwise it opens with the button.
  const open = formOpen ?? (data.length === 0 || create.isPending)

  return (
    <section>
      <p>
        <Link to={`/v/${venueId}`}>{t('ingredients.back')}</Link>
      </p>
      <h2>{t('ingredients.title')}</h2>
      {open ? (
        <IngredientForm create={create} units={units.data} today={today} />
      ) : (
        <button type="button" onClick={() => setFormOpen(true)}>
          {t('ingredients.newButton')}
        </button>
      )}
      <label>
        <input
          type="checkbox"
          checked={showArchived}
          onChange={(event) =>
            setParams(event.target.checked ? { archived: '1' } : {}, { replace: true })
          }
        />{' '}
        {t('ingredients.showArchived')}
      </label>
      {data.length === 0 ? (
        <p>{t('ingredients.empty')}</p>
      ) : (
        <IngredientList venueId={venueId} ingredients={data} />
      )}
    </section>
  )
}
