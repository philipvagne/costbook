import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '../api/errors'
import type { IngredientDetail, useChangeIngredient } from '../api/ingredients'
import { fieldOfError } from '../lib/fieldOfError'
import { useGuardedSend } from '../lib/useGuardedSend'
import ErrorMessage from './ErrorMessage'
import fields from './fields.module.css'

type Props = {
  ingredient: IngredientDetail
  change: ReturnType<typeof useChangeIngredient> // the page owns the request
}

// The top of the ingredient page: the name, and the things that change the ingredient itself:
// rename, archive, restore. Prices are handled elsewhere on the page.
export default function IngredientHeader({ ingredient, change }: Props) {
  const { t } = useTranslation()
  const [renaming, setRenaming] = useState(false)
  const [restoreToo, setRestoreToo] = useState(false) // the rename form was opened by a refused restore
  const [name, setName] = useState(ingredient.name)
  const [status, setStatus] = useState('')
  const { busy, send } = useGuardedSend()
  const backToButton = useRef(false) // the cursor returns to "Byt namn" when the form closes

  const code = change.error instanceof ApiError ? change.error.code : null
  const nameCode = code && fieldOfError(code) === 'name' ? code : null

  // After a name error the cursor goes to the name field (not while it is locked).
  useEffect(() => {
    if (nameCode && renaming && !busy) document.getElementById('rename-name')?.focus()
  }, [change.error, nameCode, renaming, busy])

  // After the rename form closes (saved or cancelled) the cursor goes back to "Byt namn".
  useEffect(() => {
    if (!renaming && backToButton.current) {
      document.getElementById('rename-button')?.focus()
      backToButton.current = false
    }
  }, [renaming])

  function startRename() {
    change.reset()
    setStatus('')
    setName(ingredient.name)
    setRestoreToo(false)
    setRenaming(true)
  }

  function closeRename() {
    backToButton.current = true
    setRenaming(false)
    setRestoreToo(false)
    change.reset()
  }

  function saveName(event: FormEvent) {
    event.preventDefault()
    void send(
      () => change.mutateAsync({ name: name.trim(), ...(restoreToo ? { archived: false } : {}) }),
      () => {
        closeRename()
        setStatus(t(restoreToo ? 'ingredients.restoredDone' : 'ingredients.renamed'))
      },
    )
  }

  function archive() {
    setStatus('')
    change.reset()
    void send(
      () => change.mutateAsync({ archived: true }),
      () => setStatus(t('ingredients.archivedDone')),
    )
  }

  function restore() {
    setStatus('')
    change.reset()
    void send(
      async () => {
        try {
          return await change.mutateAsync({ archived: false })
        } catch (error) {
          // The name was taken meanwhile: open the name field, with the message there, so the
          // person can pick another name and restore in one go.
          if (error instanceof ApiError && error.code === 'duplicate_ingredient_name') {
            setName(ingredient.name)
            setRestoreToo(true)
            setRenaming(true)
          }
          throw error
        }
      },
      () => setStatus(t('ingredients.restoredDone')),
    )
  }

  return (
    <div>
      <h2>
        {ingredient.name}
        {ingredient.archived && <span> {t('ingredients.archivedBadge')}</span>}
      </h2>
      <p>{t(`ingredients.kind.${ingredient.unit_family}`)}</p>

      {renaming ? (
        <form onSubmit={saveName}>
          <fieldset disabled={busy} className={fields.bare}>
            <div className={fields.field}>
              <label htmlFor="rename-name">{t('ingredients.nameLabel')}</label>
              <input
                id="rename-name"
                type="text"
                autoFocus
                aria-invalid={nameCode ? true : undefined}
                aria-describedby={nameCode ? 'rename-error' : undefined}
                value={name}
                onChange={(event) => {
                  if (busy) return
                  setName(event.target.value)
                  change.reset()
                }}
              />
              {nameCode && (
                <p id="rename-error" role="alert" className={fields.error}>
                  {t(`errors.${nameCode}`)}
                </p>
              )}
            </div>
            <div>
              <button type="submit" disabled={name.trim() === ''}>
                {t(restoreToo ? 'ingredients.renameAndRestore' : 'ingredients.renameSave')}
              </button>{' '}
              <button type="button" onClick={closeRename}>
                {t('ingredients.cancel')}
              </button>
            </div>
          </fieldset>
        </form>
      ) : (
        <p>
          <button type="button" id="rename-button" onClick={startRename}>
            {t('ingredients.rename')}
          </button>{' '}
          {!ingredient.archived && (
            <button type="button" disabled={busy} onClick={archive}>
              {t('ingredients.archive')}
            </button>
          )}
        </p>
      )}

      {ingredient.archived && (
        <p>
          {t('ingredients.archivedNote')}{' '}
          <button type="button" disabled={busy} onClick={restore}>
            {t('ingredients.restore')}
          </button>
        </p>
      )}
      {change.isError && !nameCode && <ErrorMessage error={change.error} />}
      {status && <p role="status">{status}</p>}
    </div>
  )
}
