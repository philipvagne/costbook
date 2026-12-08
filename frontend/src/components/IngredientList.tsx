import { useTranslation } from 'react-i18next'
import type { Ingredient } from '../api/ingredients'
import { sortByName } from '../lib/format'
import { priceSentence } from '../lib/priceText'
import styles from './IngredientList.module.css'

function PriceText({ price }: { price: NonNullable<Ingredient['current_price']> }) {
  const { t, i18n } = useTranslation()
  return (
    <>
      <span className={styles.price}>{priceSentence(price.shown, t, i18n.language)}</span>{' '}
      <span className={styles.date}>
        {t('ingredients.priceFrom', { date: price.effective_on })}
      </span>
    </>
  )
}

// Only shows what it is given: no fetching here (the page does that).
export default function IngredientList({ ingredients }: { ingredients: Ingredient[] }) {
  const { t } = useTranslation()
  return (
    <ul className={styles.list}>
      {sortByName(ingredients).map((ingredient) => (
        <li key={ingredient.id} className={styles.row}>
          <span className={styles.name}>{ingredient.name}</span>
          <span className={styles.kind}>{t(`ingredients.kind.${ingredient.unit_family}`)}</span>
          <span className={styles.priceBox}>
            {ingredient.current_price ? (
              <PriceText price={ingredient.current_price} />
            ) : (
              <span className={styles.none}>{t('ingredients.noPrice')}</span>
            )}
          </span>
        </li>
      ))}
    </ul>
  )
}
