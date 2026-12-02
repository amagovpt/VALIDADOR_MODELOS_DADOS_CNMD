#!/usr/bin/env python3

# Copyright © 2026 ARTE,FIT/ISEL/UPL
# Permission is hereby granted, free of charge, to any person obtaining a copy of this software 
# and associated documentation files (the “Software”), to deal in the Software without restriction, 
# including without limitation the rights to use, copy, modify, merge, publish, distribute, 
# sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is 
# furnished to do so, subject to the following conditions:
# The above copyright notice and this permission notice shall be included in all copies or 
# substantial portions of the Software.
# THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, 
# INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE 
# AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, 
# DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, 
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

# @version 1.1

import argparse
import json
import sys
from pathlib import Path
from urllib.request import urlopen
from jsonschema import Draft202012Validator, FormatChecker, exceptions
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012


# Share downloaded documents across array items and validators to speed up validation in long arrays.
_schema_resources = {}


def retrieve_schema(uri):
    if uri not in _schema_resources:
        with urlopen(uri) as response:
            contents = json.load(response)
        _schema_resources[uri] = Resource.from_contents(
            contents, default_specification=DRAFT202012,
        )
    return _schema_resources[uri]


SCHEMA_REGISTRY = Registry(retrieve=retrieve_schema)

NGSI_LD_CORE_MEMBERS = {"id", "type", "@context"}
NGSI_LD_PROPERTY_TYPES = {
    "Property",
    "GeoProperty",
    "LanguageProperty",
    "VocabularyProperty",
    "JsonProperty",
    "ListProperty",
}


def positive_int(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer")

    if number < 1:
        raise argparse.ArgumentTypeError("must be greater than 0")

    return number


def load_json(path: Path):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Invalid JSON in `{path}` at line {e.lineno}, column {e.colno}: {e.msg}"
        )
    except FileNotFoundError:
        raise ValueError(f"File not found: `{path}`")


def json_path(error: exceptions.ValidationError) -> str:
    if not error.absolute_path:
        return "$"

    path = "$"
    for part in error.absolute_path:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}"
    return path


def schema_path(error: exceptions.ValidationError) -> str:
    if not error.absolute_schema_path:
        return "$"

    path = "$"
    for part in error.absolute_schema_path:
        path += f"/{part}"
    return path


def format_path(path_parts) -> str:
    if not path_parts:
        return "$"

    path = "$"
    for part in path_parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}"
    return path


def array_schema(item_schema):
    schema_version = (
        item_schema.get("$schema", "https://json-schema.org/draft/2020-12/schema")
        if isinstance(item_schema, dict)
        else "https://json-schema.org/draft/2020-12/schema"
    )

    return {
        "$schema": schema_version,
        "type": "array",
        "items": item_schema,
    }


def validation_schema(instance, schema):
    schema_is_array = isinstance(schema, dict) and schema.get("type") == "array"

    if isinstance(instance, list) and not schema_is_array:
        return array_schema(schema)

    return schema


def validate(instance, schema):
    validator = Draft202012Validator(
        schema, format_checker=FormatChecker(), registry=SCHEMA_REGISTRY,
    )
    return sorted(
        validator.iter_errors(instance),
        key=lambda e: list(e.absolute_path)
    )


def ngsi_ld_value_to_key_value(value):
    if isinstance(value, dict) and "@value" in value:
        return value["@value"]

    # Some sources encode typed dates inside a Property's value.
    if isinstance(value, dict) and value.get("type") == "DateTime" and "value" in value:
        return value["value"]

    if isinstance(value, list):
        return [ngsi_ld_value_to_key_value(item) for item in value]

    if isinstance(value, dict):
        return {
            key: ngsi_ld_value_to_key_value(item_value)
            for key, item_value in value.items()
        }

    return value


def ngsi_ld_normalized_to_key_values(instance):
    if isinstance(instance, list):
        return [
            ngsi_ld_normalized_to_key_values(entity)
            for entity in instance
        ]

    if not isinstance(instance, dict):
        return instance

    converted = {}

    for attr_name, attr_value in instance.items():
        if attr_name in NGSI_LD_CORE_MEMBERS:
            converted[attr_name] = attr_value
            continue

        if not isinstance(attr_value, dict):
            converted[attr_name] = attr_value
            continue

        attr_type = attr_value.get("type")

        if attr_type == "Relationship" and "object" in attr_value:
            converted[attr_name] = ngsi_ld_value_to_key_value(attr_value["object"])
        elif attr_type in NGSI_LD_PROPERTY_TYPES and "value" in attr_value:
            converted[attr_name] = ngsi_ld_value_to_key_value(attr_value["value"])
        else:
            converted[attr_name] = attr_value

    return converted


def validate_ngsi_ld_normalized(instance, schema=None, max_findings=100):
    entities = instance if isinstance(instance, list) else [instance]
    required = set(schema.get("required", [])) if isinstance(schema, dict) else set()
    findings = []
    truncated = False

    def add(path_parts, message):
        nonlocal truncated

        if len(findings) >= max_findings:
            truncated = True
            return

        findings.append({
            "location": format_path(path_parts),
            "message": message,
        })

    for entity_index, entity in enumerate(entities):
        entity_path = [entity_index] if isinstance(instance, list) else []

        if not isinstance(entity, dict):
            add(entity_path, "NGSI-LD entities must be JSON objects.")
            continue

        if not isinstance(entity.get("id"), str):
            add(entity_path + ["id"], "NGSI-LD normalized entities must have a string `id`.")

        if not isinstance(entity.get("type"), str):
            add(entity_path + ["type"], "NGSI-LD normalized entities must have a string `type`.")

        for attr_name, attr_value in entity.items():
            if attr_name in NGSI_LD_CORE_MEMBERS:
                continue

            attr_path = entity_path + [attr_name]

            if not isinstance(attr_value, dict):
                # Metadata may be represented as a plain value and may use
                # names outside the NGSI-LD core vocabulary.
                continue

            attr_type = attr_value.get("type")

            if not isinstance(attr_type, str):
                add(attr_path + ["type"], "NGSI-LD normalized attributes must have a string `type`.")
                continue

            if attr_type == "Relationship":
                if "object" not in attr_value:
                    add(attr_path, "NGSI-LD `Relationship` attributes must contain `object`.")
                elif attr_name in required and isinstance(attr_value["object"], str) and not attr_value["object"].strip():
                    add(attr_path + ["object"], "Required NGSI-LD attribute must not have an empty string value.")
            elif attr_type == "GeoProperty":
                geo_value = attr_value.get("value")
                if "value" not in attr_value:
                    add(attr_path, "NGSI-LD `GeoProperty` attributes must contain `value`.")
                elif not isinstance(geo_value, dict):
                    add(attr_path + ["value"], "NGSI-LD `GeoProperty` value must be a GeoJSON object.")
                elif "type" not in geo_value or "coordinates" not in geo_value:
                    add(
                        attr_path + ["value"],
                        "NGSI-LD `GeoProperty` value must contain GeoJSON `type` and `coordinates`.",
                    )
            elif attr_type in NGSI_LD_PROPERTY_TYPES:
                if "value" not in attr_value:
                    add(attr_path, f"NGSI-LD `{attr_type}` attributes must contain `value`.")
                elif attr_name in required and isinstance(attr_value["value"], str) and not attr_value["value"].strip():
                    add(attr_path + ["value"], "Required NGSI-LD attribute must not have an empty string value.")
            else:
                add(
                    attr_path + ["type"],
                    f"`{attr_type}` is not a recognized NGSI-LD normalized attribute type.",
                )

    return findings, truncated


def markdown_report(
    errors,
    warnings=None,
    instance_count=None,
    normalized_errors=None,
    normalized_truncated=False,
):
    warnings = warnings or []
    normalized_errors = normalized_errors or []

    if not errors and not warnings and not normalized_errors:
        if instance_count is None:
            message = "JSON is valid against the schema."
        elif instance_count == 1:
            message = "The JSON object in the array is valid against the schema."
        else:
            message = f"All {instance_count} JSON objects in the array are valid against the schema."

        return f"# JSON Validation Report\n\n **Success:** {message}\n"

    lines = ["# JSON Validation Report", ""]

    if errors:
        lines.append(f"## Errors ({len(errors)})")
        lines.append("")

        for i, error in enumerate(errors, start=1):
            lines.extend([
                f"### Error {i}",
                "",
                f"- **Location:** `{json_path(error)}`",
                f"- **Schema rule:** `{schema_path(error)}`",
                f"- **Message:** {error.message}",
                ""
            ])

    if normalized_errors:
        lines.append(f"## NGSI-LD Normalized Errors ({len(normalized_errors)})")
        lines.append("")

        for i, error in enumerate(normalized_errors, start=1):
            lines.extend([
                f"### NGSI-LD Error {i}",
                "",
                f"- **Location:** `{error['location']}`",
                f"- **Message:** {error['message']}",
                ""
            ])

        if normalized_truncated:
            lines.extend([
                "> More NGSI-LD normalized errors were found, but the report was capped.",
                ""
            ])

    if warnings:
        lines.append(f"## Warnings ({len(warnings)})")
        lines.append("")

        for i, warning in enumerate(warnings, start=1):
            lines.extend([
                f"### Warning {i}",
                "",
                f"- {warning}",
                ""
            ])

    return "\n".join(lines)


def validate_xml(input_path, schema_path):
    """Validate XML against XSD 1.0 and return structured findings."""
    try:
        from lxml import etree
    except ImportError:
        raise ValueError("XML validation requires lxml. Install it with `python3 -m pip install lxml`.")

    def parse(path):
        parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
        document = etree.parse(str(path), parser)
        if document.docinfo.doctype:
            raise ValueError(f"DOCTYPE declarations are not supported in `{path}`.")
        return document

    try:
        schema = etree.XMLSchema(parse(schema_path))
    except (etree.XMLSyntaxError, etree.XMLSchemaParseError) as error:
        raise ValueError(f"Invalid XML Schema in `{schema_path}`: {error}")

    try:
        document = parse(input_path)
    except etree.XMLSyntaxError as error:
        raise ValueError(f"Invalid XML in `{input_path}`: {error}")

    if schema.validate(document):
        return []

    return [{"location": error.path or "/", "line": error.line,
             "column": error.column, "rule": error.type_name, "message": error.message}
            for error in schema.error_log]


def xml_validation_report(input_path, schema_path):
    """Validate an XML document against XSD 1.0 and return report and exit code."""
    errors = validate_xml(input_path, schema_path)
    if not errors:
        return "# XML Validation Report\n\n✅ **Success:** XML is valid against the schema.\n", 0
    lines = ["# XML Validation Report", "", f"## Errors ({len(errors)})", ""]
    for index, error in enumerate(errors, start=1):
        lines.extend([
            f"### Error {index}", "",
            f"- **Location:** `{error['location']}`",
            f"- **Line:** {error['line']}, **Column:** {error['column']}",
            f"- **Schema rule:** `{error['rule']}`",
            f"- **Message:** {error['message']}", "",
        ])
    return "\n".join(lines), 1


def main():
    parser = argparse.ArgumentParser(
        description="Validate JSON against JSON Schema or XML against XSD and output a Markdown report."
    )

    parser.add_argument(
        "input_file",
        help="Path to the JSON or XML file to validate"
    )

    parser.add_argument(
        "schema_file",
        help="Path to the JSON Schema or XML Schema (XSD) file"
    )

    parser.add_argument(
        "--format", choices=("auto", "json", "xml"), default="auto",
        help="Input format (default: XML for .xml input or .xsd schema, otherwise JSON)"
    )

    parser.add_argument(
        "-o",
        "--output",
        help="Optional path to write the Markdown report"
    )

    parser.add_argument(
        "--ngsi-ld-normalized",
        "--ngsi-ld-normalised",
        action="store_true",
        help="Also check that entities use NGSI-LD normalized representation"
    )

    parser.add_argument(
        "--max-normalized-errors",
        type=positive_int,
        default=100,
        help="Maximum number of NGSI-LD normalized errors to include in the report"
    )

    args = parser.parse_args()
    input_format = args.format
    if input_format == "auto":
        input_format = "xml" if (
            Path(args.input_file).suffix.lower() == ".xml"
            or Path(args.schema_file).suffix.lower() == ".xsd"
        ) else "json"
    if input_format == "xml" and args.ngsi_ld_normalized:
        parser.error("--ngsi-ld-normalized is only supported for JSON input")

    try:
        if input_format == "xml":
            report, exit_code = xml_validation_report(Path(args.input_file), Path(args.schema_file))
            if args.output:
                Path(args.output).write_text(report, encoding="utf-8")
            else:
                print(report)
            sys.exit(exit_code)

        json_data = load_json(Path(args.input_file))
        schema = load_json(Path(args.schema_file))

        try:
            Draft202012Validator.check_schema(schema)
        except exceptions.SchemaError as e:
            report = "\n".join([
                "# JSON Validation Report",
                "",
                "## Schema Error",
                "",
                f"- **Location:** `{schema_path(e)}`",
                f"- **Message:** {e.message}",
                ""
            ])

            if args.output:
                Path(args.output).write_text(report, encoding="utf-8")
            else:
                print(report)

            sys.exit(2)

        normalized_errors = []
        normalized_truncated = False
        schema_data = json_data

        if args.ngsi_ld_normalized:
            normalized_errors, normalized_truncated = validate_ngsi_ld_normalized(
                json_data,
                schema=schema,
                max_findings=args.max_normalized_errors,
            )
            schema_data = ngsi_ld_normalized_to_key_values(json_data)

        schema_to_validate = validation_schema(schema_data, schema)
        instance_count = len(schema_data) if isinstance(schema_data, list) else None

        errors = validate(schema_data, schema_to_validate)

        report = markdown_report(
            errors,
            instance_count=instance_count,
            normalized_errors=normalized_errors,
            normalized_truncated=normalized_truncated,
        )

        if args.output:
            Path(args.output).write_text(report, encoding="utf-8")
        else:
            print(report)

        sys.exit(1 if errors or normalized_errors else 0)

    except (ValueError, OSError) as e:
        report = "\n".join([
            f"# {input_format.upper()} Validation Report",
            "",
            "## Error",
            "",
            f"- {e}",
            ""
        ])

        if args.output:
            Path(args.output).write_text(report, encoding="utf-8")
        else:
            print(report)

        sys.exit(2)


if __name__ == "__main__":
    print("Validator started", file=sys.stderr)
    main()
