import { useTranslation } from 'react-i18next'
import type { CheckAnswer } from '../api/invoices'
import { withDecimalSeparator } from '../lib/format'
import { priceSentence } from '../lib/priceText'
import styles from './InvoiceReview.module.css'

type Props = { result: CheckAnswer }

// What the API found when it checked the draft. Every number here came from the API: this
// component only picks the words and puts a decimal comma in Swedish.
export default function CheckResult({ result }: Props) {
  const { t, i18n } = useTranslation()
  const kr = (amount: string) =>
    t('invoices.kr', { amount: withDecimalSeparator(amount, i18n.language) })
  const priced = result.lines.filter((line) => line.shown !== null)

  return (
    <section className={styles.result} aria-labelledby="check-heading">
      <h3 id="check-heading" tabIndex={-1}>
        {t('invoices.checkTitle')}
      </h3>
      <dl>
        <dt>{t('invoices.linesSum')}</dt>
        <dd>{kr(result.lines_sum)}</dd>
        <dt>{t('invoices.typedTotal')}</dt>
        <dd>{result.total_given ? kr(result.total_ex_moms) : t('invoices.notFilledIn')}</dd>
        {result.total_given && (
          <>
            <dt>{t('invoices.difference')}</dt>
            <dd className={result.mismatch ? styles.bad : undefined}>{kr(result.difference)}</dd>
          </>
        )}
        {result.to_pay_difference !== null && (
          <>
            <dt>{t('invoices.toPayDifference')}</dt>
            <dd>{kr(result.to_pay_difference)}</dd>
          </>
        )}
        {result.moms_from_lines !== null && (
          <>
            <dt>{t('invoices.momsFromLines')}</dt>
            <dd>{kr(result.moms_from_lines)}</dd>
          </>
        )}
      </dl>
      <p role="status" className={result.mismatch ? styles.bad : undefined}>
        {!result.total_given
          ? t('invoices.review.notCompared')
          : result.mismatch
            ? t('invoices.mismatchText')
            : t('invoices.matchesText')}
      </p>
      {priced.length > 0 && (
        <ul className={styles.plainList}>
          {priced.map((line) => (
            <li key={line.line} className={styles.item}>
              <strong>{t('invoices.lineHeading', { n: line.line })}</strong>
              <span>
                {t('invoices.paid', {
                  amount: kr(line.price_paid ?? ''),
                })}
              </span>
              {line.shown && <span>{priceSentence(line.shown, t, i18n.language)}</span>}
              <span>
                {line.current
                  ? t('invoices.currentPrice', {
                      price: priceSentence(line.current, t, i18n.language),
                    })
                  : t('invoices.noCurrentPrice')}
              </span>
            </li>
          ))}
        </ul>
      )}
      {result.warnings.length > 0 && (
        <ul className={styles.plainList}>
          {result.warnings.map((warning, index) => (
            <li key={index} role="note">
              {t(`invoices.warning.${warning.code}`, { n: warning.line ?? 0 })}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
