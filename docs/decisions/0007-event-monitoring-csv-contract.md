# ADR 0007: Event Monitoring CSV Contract

## Status

Accepted and implemented for Milestone 8A.

## Context

Salesforce Event Monitoring data is delivered as CSV, which the line-oriented
debug-log ingestion and parser cannot represent: one logical record may span
several physical lines, and a header defines the meaning of each position.
Later work needs a lossless, schema-neutral CSV layer before any
Salesforce-specific interpretation is added.

## Decision

The CSV pipeline is separate from the debug-log pipeline:

```text
ingest_csv() -> IngestedCsv -> parse_csv() -> ParsedCsv
```

`event_monitoring_csv_ingestion.py`, `event_monitoring_csv_parsing.py`, and
`models/event_monitoring_csv.py` contain it. It uses only the standard library.
Its types and errors are independent of the log contract, so a few small
file-reading helpers are repeated rather than shared, leaving the log modules
unchanged.

### Ingestion

- Paths and file-like inputs are accepted; only the `.csv` extension is
  supported, and it is checked before content is read.
- For file-like inputs an explicit filename takes precedence over `.name`.
  Seekable streams are read from the start and their position is restored.
- A seekable stream whose position cannot be recorded and rewound, such as a
  text file partly iterated with `next()`, raises `UnreadableCsvError` without
  being read. Reading from its current position would silently drop content.
- If the original position cannot be restored after reading, ingestion raises
  `UnreadableCsvError` and returns no result. If reading also failed, that error
  is raised and the restore failure is attached as a note.
- Non-seekable streams are read from their current position, so anything a
  caller has already consumed is not included.
- Bytes are decoded strictly as UTF-8, with or without a byte-order mark. Any
  other encoding must be named by the caller. There is no fallback encoding,
  unlike log ingestion.
- A leading byte-order mark is not part of the content. Newline characters are
  otherwise preserved as received.
- Byte size is recorded for byte input and is unknown for text streams.
- For byte input the recorded encoding is the codec used to decode. For text
  streams it is the encoding the stream declares, or `None`. A caller-supplied
  `encoding` is checked for validity but is neither applied nor recorded.

### Parsing

- `csv.reader` runs with a comma delimiter, double-quote escaping, and
  `strict=True`.
- Physical lines end at CR, LF, or CRLF only. `str.splitlines()` is not used
  because it also splits on characters that are valid CSV field data.
- The first record is the header. Data records are numbered from 1; header
  evidence has no record number. Line spans are physical, 1-based, and
  inclusive.
- Decoded content is held once on `IngestedCsv`. `ParsedCsv` keeps line-start
  offsets, and `record_text()` slices the original text for any evidence span.
- A record whose width differs from the header is retained unchanged, without
  padding or truncation, with a `ROW_WIDTH_MISMATCH` warning. A blank line is a
  record with no fields.
- Malformed quoting raises `MalformedCsvError` with a structured diagnostic and
  no partial result.
- Every diagnostic carries the source ID, including one for empty input, which
  has no line evidence.
- Parsing errors keep their diagnostics when copied or pickled.

### Schema

- A missing header or duplicate header names raise `CsvSchemaError`. The header
  must be on the first line; empty content and a blank first line are reported
  with different messages.
- A `CsvSchemaManifest` is optional. It declares required and optional columns,
  may forbid additional columns, and may require declared columns to appear in
  declared relative order. Columns are stored as a tuple. Additional columns are
  allowed and order is not enforced by default.
- Header names are matched exactly, without trimming or case folding.
- A manifest violation raises `CsvSchemaError` listing each violation of the
  checks requested. The caller still holds the `IngestedCsv`.
- Declared field types are metadata. No value is converted or validated.
- Manifest declarations are validated: column names must be non-empty strings,
  `field_type` must be a `CsvFieldType` value, and every column must be a
  `CsvColumnSpec`.

## Limitations

- A caller's text stream that translates newlines or replaces undecodable
  characters does so before ingestion sees the content. Open text streams with
  `newline=""` and strict error handling, or pass bytes.
- A headerless file cannot be detected; its first record is read as the header.
- UTF-16 input without a byte-order mark is not reliably detected. ASCII-range
  text is also valid UTF-8, so it can decode into NUL-laden fields without an
  error. Name the encoding (`utf-16-le` or `utf-16-be`) for such input.
- Some streams, such as those from `codecs.open()`, buffer ahead and report a
  position that does not match what has been read. Their position can be
  restored incorrectly without an error.
- As in `csv.reader`, a quote inside an unquoted field is literal data.
- Fields longer than `csv.field_size_limit()` raise `MalformedCsvError` with
  `FIELD_SIZE_LIMIT_EXCEEDED`. See below.
- Content and parsed records are held in memory; there is no streaming mode,
  and memory use can substantially exceed the source file size. In a
  `tracemalloc` measurement of synthetic files from 4 to 47 MB with short quoted
  fields, parsed results retained about 7 to 10 times the file size and peaked
  at about 11 to 14 times. Real exports have not been measured.
- This generic CSV layer has no Salesforce-specific schema or event
  interpretation. ApexExecution interpretation is a separate layer built on it
  (ADR 0008); QueuedExecution interpretation was added to that layer later
  (ADR 0009). There is no CSV reporting or UI.

## Field-size limit

The parser uses the limit of the standard-library `csv` module, which CPython
sets to 131,072 characters by default. It is a Python default, not a documented
Salesforce limit. The parser reads it and never changes it, because it applies
to the whole process.

- Whether legitimate Event Monitoring exports contain longer fields has not been
  verified. Such a file is rejected as a whole.
- An unclosed quote also produces an ever-growing field. When it passes the
  limit before the end of the content, it is reported as
  `FIELD_SIZE_LIMIT_EXCEEDED` rather than `MALFORMED_CSV`; `csv` does not say
  which happened.
- `csv` raises one exception type, so the size-limit code is selected from the
  exception text.

## Sensitive information

CSV values and header names may contain sensitive Salesforce information, so
treat parsed results, diagnostics, and exceptions as sensitive.

- Messages for duplicate and undeclared columns identify them by position.
  Messages about missing or misordered columns use names from the manifest.
- A diagnostic's `column_name` holds header text. In a headerless file that is
  data from the first record.
- Ingestion errors can contain file paths or names, and a chained
  `UnicodeDecodeError` retains the input bytes.
