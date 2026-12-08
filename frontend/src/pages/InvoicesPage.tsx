import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { useInvoices } from '../api/invoices'
import LoadError from '../components/LoadError'
import styles from '../components/InvoiceReview.module.css'
import { withDecimalSeparator } from '../lib/format'

// The venue's saved invoices, newest first (the API orders them).
export default function InvoicesPage() {
  const { t, i18n } = useTranslation()
  const { venueId = '' } = useParams()
  const list = useInvoices(venueId)

  if (list.error) return <LoadError error={list.error} retry={() => void list.refetch()} />
  if (!list.data) return <p role="status">{t('invoices.loading')}</p>

  return (
    <section>
      <p>
        <Link to={`/v/${venueId}`}>{t('invoices.backHome')}</Link>
      </p>
      <h2>{t('invoices.title')}</h2>
      <p>
        <Link to={`/v/${venueId}/invoices/new`}>{t('invoices.newButton')}</Link>
      </p>
      <p>
        <Link to={`/v/${venueId}/invoices/upload`}>{t('invoices.upload.link')}</Link>
      </p>
      <p>
        <Link to={`/v/${venueId}/invoices/matches`}>{t('invoices.matchesLink')}</Link>
      </p>
      {list.data.length === 0 ? (
        <p>{t('invoices.empty')}</p>
      ) : (
        <ul className={styles.plainList}>
          {list.data.map((invoice) => (
            <li key={invoice.id} className={styles.item}>
              <span>{invoice.invoice_date}</span>
              <Link to={`/v/${venueId}/invoices/${invoice.id}`}>
                {invoice.supplier_name}
                {invoice.invoice_number ? ` · ${invoice.invoice_number}` : ''}
              </Link>
              <span>
                {t('invoices.kr', {
                  amount: withDecimalSeparator(invoice.total_ex_moms, i18n.language),
                })}
              </span>
              <span>{t('invoices.lineCount', { count: invoice.line_count })}</span>
              {invoice.mismatch && (
                <strong className={styles.tag}>{t('invoices.mismatchTag')}</strong>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
