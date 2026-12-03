# CFO Studio reference template

This is a synthetic report fixture, not actual Hue Cycle accounts or a production CFO service. All monetary data in model.json is represented in INR lakh as decimal strings. Client names are fictional. The sample renderer computes and asserts totals but is tailored to the example reporting month: edit narrative, date labels and illustrative decisions if substituting a different model. Do not use this reference renderer as an authoritative statutory report.

## Regenerate the reference PDF and HTML

Python 3.12+ recommended. Install WeasyPrint 68 and its platform-specific system dependencies (Pango/Harfbuzz). Inter is an optional font fallback; no fonts distributed. See https://doc.courtbouillon.org/weasyprint/stable/first_steps.html.

```
python -m pip install 'weasyprint==68.0'
python report.py model.json report.pdf
```

The PDF and self-contained HTML are generated together. Arithmetic checks intentionally fail if the demonstration model is internally inconsistent. Read the included Information Architecture before adapting this prototype to production. It describes actual data contracts, permissions, missing-data behaviour, report governance and release tests; none of those backend capabilities is claimed to be implemented here.
