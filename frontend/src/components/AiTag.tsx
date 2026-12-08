import { useTranslation } from 'react-i18next'
import styles from './fields.module.css'

// The sign next to a box the AI filled in: the word "AI" for the eyes and the sentence
// "Läst av AI, kontrollera" for a screen reader (the box points at it with aria-describedby).
export const aiHintId = (id: string) => `${id}-ai`

export default function AiTag({ id }: { id: string }) {
  const { t } = useTranslation()
  return (
    <>
      <span className={styles.aiTag} aria-hidden="true" title={t('invoices.review.ai.hint')}>
        {t('invoices.review.ai.tag')}
      </span>
      <span id={aiHintId(id)} className={styles.visuallyHidden}>
        {t('invoices.review.ai.hint')}
      </span>
    </>
  )
}
