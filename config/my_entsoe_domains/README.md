# My ENTSO-E Domains Configuration

The `domains.yml` file in this directory is your single configuration point for
selecting which ENTSO-E publication domains and data folders to download.

## Quick Start

1. Open `domains.yml`
2. Uncomment the domains and folders you want to ingest
3. Run the pipeline — the generator reads this file and produces the active checklist at `.data/my_entsoe_domains.yml`

## Configuration Format

```yaml
environments:
  PROD:                          # Target environment (PROD or IOP)
    Load:                        # Domain name
      - ActualTotalLoad_6.1.A_r3 # Publication folder to download
      - DayAheadTotalLoadForecast_6.1.B_r3
    Generation:                  # Another domain
      - AggregatedGenerationPerType_16.1.B_C_r3
```

### Environment Keys

- `PROD` — ENTSO-E Production platform (real data)
- `IOP` — ENTSO-E Integration/Test platform (staging data, usually has more publications)

### Domain Shorthand

To enable **all** folders in a domain, set the domain to `true`:

```yaml
environments:
  PROD:
    Load: true    # Downloads all 3 Load publications
```

### Sub-folder Selection

For publications with sub-structure, you can specify sub-folders:

```yaml
environments:
  PROD:
    Generation:
      AggregatedGenerationPerType_16.1.B_C_r3:
        - subfolder_name
```

## Finding Available Publications

- **Full catalog:** `fms_metadata/overview.yml` — lists every domain and publication folder available on the ENTSO-E FMS
- **Storage footprint:** `fms_metadata/sizes/` — size reports per environment (iop_tp_export.yml, prod_tp_export.yml)
- **Domain documentation:** `fms_metadata/business_context_catalog/entsoe_domains_overview_detailed.yml` — detailed descriptions of each domain and its publications

## How It Works

The pipeline reads `config/my_entsoe_domains/domains.yml` as a template. If the file defines a full `environments` structure, it's used directly. Otherwise, the generator expands it using the overview catalog to produce a complete checklist.

The generated checklist is written to `.data/my_entsoe_domains.yml` (auto-generated, do not edit manually).
