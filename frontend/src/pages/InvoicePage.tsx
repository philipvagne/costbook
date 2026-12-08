import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useDeleteInvoice, useInvoice } from '../api/invoices'
import DeleteInvoice from '../components/DeleteInvoice'
import styles from '../components/InvoiceReview.module.css'
import LoadError from '../components/LoadError'
import { withDecimalSeparator } from '../lib/format'
import { priceSentence } from '../lib/priceText'

// One saved invoice: header, totals, every line, and what each ingredient line made.
export default function InvoicePage() {
  const { t, i18n } = useTranslation()
  const { venueId = '', invoiceId = '' } = useParams()
  const navigate = useNavigate()
  const one = useInvoice(venueId, invoiceId)
  const remove = useDeleteInvoice(venueId, invoiceId)

  if (one.error) return <LoadError error={one.error} retry={() => void one.refetch()} />
  if (!one.data) return <p role="status">{t('invoices.loading')}</p>
  const invoice = one.data
  const kr = (amount: string) =>
    t('invoices.kr', { amount: withDecimalSeparator(amount, i18n.language) })
  // A pant line that belongs to a product is shown under that product, not in the main list.
  const isAttachedPant = (line: (typeof invoice.lines)[number]) =>
    line.kind === 'pant' && line.attaches_to_line !== null
  const shownLines = invoice.lines.filter((line) => !isAttachedPant(line))
  const attachedTo = (position: number) =>
    invoice.lines.filter((line) => isAttachedPant(line) && line.attaches_to_line === position)
  const priceCount = invoice.lines.filter((l) => l.price !== null && !l.price.removed).length

  return (
    <section>
      <p>
        <Link to={`/v/${venueId}/invoices`}>{t('invoices.back')}</Link>
      </p>
      <h2>
        {invoice.supplier_name}
        {invoice.invoice_number ? ` · ${invoice.invoice_number}` : ''}
      </h2>
      <dl className={styles.result}>
        <dt>{t('invoices.dateLabel')}</dt>
        <dd>{invoice.invoice_date}</dd>
        <dt>{t('invoices.linesSum')}</dt>
        <dd>{kr(invoice.lines_sum)}</dd>
        <dt>{t('invoices.totalExMomsShort')}</dt>
        <dd>{kr(invoice.total_ex_moms)}</dd>
        <dt>{t('invoices.difference')}</dt>
        <dd className={invoice.mismatch ? styles.bad : undefined}>{kr(invoice.difference)}</dd>
        {invoice.moms_total !== null && (
          <>
            <dt>{t('invoices.momsTotalLabel')}</dt>
            <dd>{kr(invoice.moms_total)}</dd>
          </>
        )}
        {invoice.total_to_pay !== null && (
          <>
            <dt>{t('invoices.totalToPayLabel')}</dt>
            <dd>{kr(invoice.total_to_pay)}</dd>
          </>
        )}
      </dl>
      {invoice.mismatch && <p className={styles.bad}>{t('invoices.savedMismatch')}</p>}
      <h3>{t('invoices.linesHeading')}</h3>
      <ul className={styles.plainList}>
        {shownLines.map((line) => (
          <li key={line.id} className={styles.item}>
            <strong>{t('invoices.lineHeading', { n: line.position })}</strong>
            <span>{t(`invoices.kind.${line.kind}`)}</span>
            <span>{line.text}</span>
            <span>{kr(line.line_total)}</span>
            {line.ingredient && (
              <Link to={`/v/${venueId}/ingredients/${line.ingredient.id}`}>
                {line.ingredient.name}
              </Link>
            )}
            {line.ingredient?.created_here && <strong>{t('invoices.newTag')}</strong>}
            {line.price && !line.price.removed && (
              <span>
                {t('invoices.madePrice', {
                  price: priceSentence(line.price.shown, t, i18n.language),
                })}
              </span>
            )}
            {line.price?.removed && <span>{t('invoices.priceRemoved')}</span>}
            {line.attaches_to_line !== null && (
              <span>{t('invoices.discountOn', { n: line.attaches_to_line })}</span>
            )}
            {attachedTo(line.position).length > 0 && (
              <ul className={styles.plainList}>
                {attachedTo(line.position).map((pant) => (
                  <li key={pant.id} className={styles.item}>
                    <span>{t('invoices.pantUnder')}</span>
                    <span>{pant.text}</span>
                    <span>{kr(pant.line_total)}</span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      <DeleteInvoice
        remove={remove}
        priceCount={priceCount}
        onDeleted={() => navigate(`/v/${venueId}/invoices`)}
      />
    </section>
  )
}
