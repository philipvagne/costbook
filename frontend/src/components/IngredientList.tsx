import { useTranslation } from 'react-i18next'
import type { Ingredient } from '../api/ingredients'
import { isCheaperThanOneOre, sortByName, withDecimalSeparator } from '../lib/format'
import styles from './IngredientList.module.css'

// The current price as one sentence: "445,71 kr per l", or "under 0,01 kr per l" for a price too
// small to show in öre. The API worked it out; this only chooses the words.
function PriceText({ price }: { price: NonNullable<Ingredient['current_price']> }) {
  const { t, i18n } = useTranslation()
  const unit = t(`units.${price.shown.unit}`)
  const text = isCheaperThanOneOre(price.shown)
    ? t('ingredients.priceCheap', { limit: withDecimalSeparator('0.01', i18n.language), unit })
    : t('ingredients.price', {
        price: withDecimalSeparator(price.shown.rounded, i18n.language),
        unit,
      })
  return (
    <>
      <span className={styles.price}>{text}</span>{' '}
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
