"""Execute one toolkit job in a child process, keeping the reader responsive."""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from rt_pdf.tools import operations as pdf


def _publish_new_files(files):
    # Reserve all names before publishing. This also works on removable FAT media.
    reserved = []
    try:
        for _, target in files:
            with target.open("xb"):
                reserved.append(target)
        for source, target in files:
            os.replace(source, target)
    except OSError:
        for path in reserved:
            path.unlink(missing_ok=True)
        raise


def run_job(tool, files, destination, options, replace_existing=False, delivery=None):
    source = files[0]
    if tool in ("text", "notes") and delivery == "clipboard":
        extract = pdf.revision_notes if tool == "notes" else pdf.study_text
        return {"text": extract(source, **options), "paths": [],
                "message": "Revision notes copied." if tool == "notes" else "Text copied."}
    dest = Path(destination)
    batch = tool in {"split", "images"}
    folder_output = batch and delivery in (None, "folder")
    if not folder_output and any(dest.resolve() == Path(f).resolve()
                                 or (dest.exists() and dest.samefile(f)) for f in files):
        raise ValueError("Choose a new filename to keep the input files intact.")
    parent = dest if folder_output else dest.parent
    message = ""
    with TemporaryDirectory(dir=parent, prefix=".rtpdf-job-") as tmp:
        out = Path(tmp) / dest.name
        if tool == "split":
            paths = pdf.split_pdf(source, output_dir=tmp, **options)
        elif tool == "images":
            paths = pdf.pdf_to_images(source, tmp, **options)
        elif tool == "merge":
            pdf.merge_pdf(files, out)
        elif tool == "convert":
            pdf.convert_imagestopdf(files, out)
        elif tool == "pages":
            pdf.extract_or_delete_pages(source, out, **options)
        elif tool == "rotate":
            pdf.rotate_pdf(source, out, **options)
        elif tool == "stamp":
            pdf.stamp_pdf(source, out, **options)
        elif tool == "security":
            operation = pdf.protect_pdf if options["protect"] else pdf.unlock_pdf
            operation(source, out, options["password"])
        elif tool == "compress":
            from rt_pdf.tools.compression import compress_pdf, compress_pdf_to_target

            if "target_size_mb" in options:
                _, before, after, met = compress_pdf_to_target(source, out, **options)
                message = "Target met." if met else "Target not reached. Saved the smallest version found."
            else:
                _, before, after = compress_pdf(source, out, **options)
            if before == after:
                reason = ("Already within the target size." if "target_size_mb" in options and met
                          else "Could not reduce this PDF further.")
                return {"paths": [], "message": f"{reason} No copy created."}
            message = f"{before / 1024:,.1f} → {after / 1024:,.1f} KiB ({1 - after / before:.1%} smaller). {message}".strip()
        elif tool == "handout":
            pdf.make_handout(source, out, **options)
        elif tool == "lecture":
            pdf.lecture_sheets(source, out, **options)
        elif tool == "notes":
            out.write_text(pdf.revision_notes(source, **options), encoding="utf-8")
        elif tool == "text":
            pdf.export_text(source, out, **options)
        else:
            raise ValueError("Unknown PDF tool.")

        if folder_output:
            outputs = [(path, dest / Path(path).name) for path in paths]
            try:
                _publish_new_files(outputs)
            except FileExistsError as error:
                raise ValueError("An output file already exists. Choose another folder.") from error
            return {"paths": [str(path) for _, path in outputs], "message": f"Saved {len(outputs)} files in {dest}"}
        if batch:
            if delivery == "zip":
                with ZipFile(out, "w") as archive:
                    for path in paths:
                        archive.write(path, Path(path).name)
                message = f"Packed {len(paths)} files into one ZIP."
            elif delivery == "single" and len(paths) == 1:
                out = Path(paths[0])
            else:
                raise ValueError("Choose a ZIP or folder for multiple files.")
        if replace_existing:
            os.replace(out, dest)
        else:
            _publish_new_files([(out, dest)])
    return {"paths": [str(dest)], "message": f"{message}\nSaved {dest}".strip()}


if __name__ == "__main__":
    try:
        result = run_job(**json.load(sys.stdin))
    except Exception as error:
        print(json.dumps({"error": str(error) or type(error).__name__}))
        sys.exit(1)
    print(json.dumps(result))
