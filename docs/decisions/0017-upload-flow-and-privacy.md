# 0017: How an uploaded invoice is read, and what is kept

**Context:** Invoices can be uploaded (PDF or photo) and read by an extractor that gives a draft. The file is a person's business document. The reader will later be a third-party AI service (M3.6).

**Choice (developer approved, 2026-12-08):**
1. **The file is the request body**, not a form. No multipart parser, no file name ever sent, so none can be logged. Type is decided by the first bytes (PDF, JPEG, PNG); at most 5 MB for an image and 10 MB for a PDF, refused while streaming. The bytes live in memory for that one request.
2. **Nothing of the file is stored or logged.** What is kept is `import_batches`: the extracted text and numbers that were proposed, and (once confirmed) what the person accepted. This is the accuracy record; it holds no file and no image. Unconfirmed batches go after 7 days.
3. **20 uploads per venue per rolling 24 hours, every attempt counted** (failures too, since a real provider may bill them). The batch row is written before the extractor is called, under a lock on the venue.
4. **The extractor is behind an interface.** The fake (development only; the app refuses to start with it elsewhere) returns canned drafts. The AI's answer is validated like any input and is only ever a suggestion: nothing changes until a person confirms.
5. **The notice promises only what we do:** we do not keep the file or the picture. It names no provider.
6. **Consent is a browser flag for now.** Before the real extractor is switched on it must be stored per user on the server, and the provider's terms (region, retention, training) read and recorded here. That is a gate for M3.6 and M7.

**Why:** A raw body avoids a library and a class of leaks. Counting attempts caps cost, not just successes. Keeping the proposal next to the acceptance lets us measure which fields people correct.

**Trade-offs:** `proposed` and `accepted` hold supplier names and product lines, so they are business data of the venue (readable by its members, deleted with the venue). A browser flag is not a legal record of consent.
