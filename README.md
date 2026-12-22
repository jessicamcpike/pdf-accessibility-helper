# PDF Accessibility Helper

Finds the PDFs on a website, suggests what to do with each one, and fixes the simple problems in a copy.

**This is an early test version.** It does not make a PDF fully accessible, and it does not guarantee compliance with any law or standard. A person needs to review every file.

## What it does

1. **Scans** a website you name and lists the PDFs it links to.
2. **Checks** each PDF for tags, title, language, image descriptions, forms, and scanned pages.
3. **Suggests** an action: fix, turn into a web page, check if an old file is still needed, or send to a specialist.
4. **Fixes** the title, language, title display, and (in tagged files) tab order. The original is never changed.

You get a web page report and a spreadsheet file (CSV).

## What it does not do

- Add tags on its own. Untagged PDFs still need tagging.
- Write image descriptions, repair tables or reading order, or read scanned text.
- Check color contrast, or judge whether existing tags and descriptions are right.
- Find PDFs that only appear after JavaScript runs.

It looks at the first 20 pages of each PDF when deciding whether the file is a scan.

## Install

You need Python 3.11 or newer. Download this project, open a terminal in its folder, and run:

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install .
```

## Use

```bash
# Scan a site and make up to 5 partly fixed copies
pdfhelper scan https://www.example.org --lang en-US --fix 5

# Check files on your computer
pdfhelper check report.pdf

# Make a partly fixed copy of one file
pdfhelper fix report.pdf --lang en-US --title "Annual Report 2026"
```

Results go in a `results` folder. By default a scan visits up to 50 pages, checks up to 25 PDFs, waits half a second between requests, and follows the site's `robots.txt`. Change the limits with `--max-pages`, `--max-pdfs`, and `--delay`. Please scan only sites you run or have permission to scan.

Use `--lang` only when every document being fixed is in that language.

### Experimental: draft tags

If you have separately installed Java and [OpenDataLoader PDF Accessure](https://github.com/opendataloader-project/opendataloader-pdf-accessure), add `--tagger-jar path/to/the.jar`. This connection has only been tested with a stand-in, not the real engine. Draft tags always need human review.

## Run the tests

```bash
pip install -e ".[dev]"
pytest
```

## License

Copyright (C) 2026 Jessica McPike. Licensed under the [GNU Affero General Public License v3.0](LICENSE) only. It comes with no warranty.
