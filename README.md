<p align="center"><img src="ENTI_LOGOTIPO H.png"alt="Logótipo ENTI — Estratégia Nacional de Territórios Inteligentes." width="500" length= "50"/>

# JSON and XML Schema Validation Tool

Version: V1.0

This project contains a small Python command line tool, `validate.py`, that validates JSON against JSON Schema or XML against XML Schema (XSD), and writes a Markdown validation report.

It supports both:

- a single JSON object
- an array of JSON objects, where each item is validated against the provided object schema

It can also optionally check whether the JSON data is represented in NGSI-LD normalized format.

## Requirements

Python 3 is required.

Install the `jsonschema` dependency before running the validator:

```bash
python3 -m pip install jsonschema
```

For XML validation, also install `lxml`:

```bash
python3 -m pip install lxml
```

## Basic Usage

```bash
python3 validate.py JSON_FILE SCHEMA_FILE
```

Example:

```bash
python3 validate.py data/WasteContainerIsle_data.json schemas/WasteContainerIsle.json
```

By default, the report is printed to the terminal.

## Validate XML

Pass an XML document and its XSD schema:

```bash
python3 validate.py data/document.xml schemas/document.xsd 
```

XML mode is selected automatically for a `.xml` input or `.xsd` schema (case insensitive). Use `--format xml` or `--format json` to select the format explicitly for files with other extensions.

XML validation supports XSD 1.0, including local schema includes and imports resolved relative to the schema file. Reports include element paths, line numbers, and validation messages. DTD declarations are rejected, external entities are not expanded, and network fetching is disabled. The NGSI-LD option applies only to JSON.

## Write A Markdown Report

Use `-o` or `--output` to write the report to a file:

```bash
python3 validate.py data/WasteContainerIsle_data.json schemas/WasteContainerIsle.json \
  -o output/wastecontainerisle-validation_report.md
```

## Validate An Array Of Objects

If the input JSON file contains a top-level array, each item in the array is validated against the schema.

```bash
python3 validate.py data/arrayWasteContainerIsle_data.json schemas/WasteContainerIsle.json \
  -o output/array-wastecontainerisle-validation_report.md
```

Validation errors for arrays include the item index in the location path.

Example:

```text
$[1505].refWasteContainer
```

This means the error was found in item `1505`, inside the `refWasteContainer` attribute.

## Check NGSI-LD Normalized Representation

Use `--ngsi-ld-normalized` to additionally check whether each entity uses NGSI-LD normalized representation:

```bash
python3 validate.py data/arrayWasteContainerIsle_data.json schemas/WasteContainerIsle.json \
  --ngsi-ld-normalized \
  -o output/array-wastecontainerisle-validation_report.md
```

The British spelling is also accepted:

```bash
python3 validate.py data/arrayWasteContainerIsle_data.json schemas/WasteContainerIsle.json \
  --ngsi-ld-normalised
```

The NGSI-LD normalized check verifies that:

- each entity is a JSON object
- each entity has a string `id`
- each entity has a string `type`
- object-valued attributes have a `type`; plain-valued metadata is ignored regardless of its name
- `Property` attributes contain `value`
- attributes listed in the schema's top-level `required` array do not have empty or whitespace-only string values
- `Relationship` attributes contain `object`
- `GeoProperty` attributes contain a GeoJSON `value`

Core members such as `id`, `type`, and `@context` are not checked as attributes.

## Limit NGSI-LD Error Output

For key-values data, the NGSI-LD normalized check can produce many errors. The report is capped at 100 NGSI-LD errors by default.

Change the cap with `--max-normalized-errors`:

```bash
python3 validate.py data/arrayWasteContainerIsle_data.json schemas/WasteContainerIsle.json \
  --ngsi-ld-normalized \
  --max-normalized-errors 25 \
  -o output/array-wastecontainerisle-validation_report.md
```

## Exit Codes

The program exits with:

- `0` when the JSON or XML is valid and all enabled checks pass
- `1` when schema validation errors or NGSI-LD normalized errors are found
- `2` when the input cannot be parsed, a file is missing, the schema itself is invalid, or a required dependency is missing

## Example Reports

Successful validation:

```markdown
# JSON Validation Report

✅ **Success:** JSON is valid against the schema.
```

Validation error:

```markdown
## Errors (1)

### Error 1

- **Location:** `$[1505].refWasteContainer`
- **Schema rule:** `$/items/allOf/2/properties/refWasteContainer/uniqueItems`
- **Message:** [...] has non-unique elements
```

NGSI-LD normalized error:

```markdown
## NGSI-LD Normalized Errors (1)

### NGSI-LD Error 1

- **Location:** `$[0].address`
- **Message:** NGSI-LD normalized attributes must be objects with `type` and `value` or `object`.
```

## License

[![MIT license](https://img.shields.io/badge/License-MIT-blue.svg)](https://choosealicense.com/licenses/mit/)

Copyright © 2026 ARTE, ISEL

<p align="center">
<img src="BARRA_PRR.png" alt="drawing" width="500" length= "100"/>
</p>
<p align="center">
<img src="Logotipo_ARTE__Horizontal_cor_pt.png" alt="drawing" width="200" length= "30"/>
</p>
