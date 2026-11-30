"""Reset the Box demo folder: Incoming/q3-sales.csv in, empty Reviewed/ for results.

Run it before a demo (or between demos) so the folder always starts the same:
    uv run python seed_box.py

Idempotent: reuses existing subfolders, replaces the CSV, clears Reviewed/.
Uses the same JWT config as the demo (see app/box_auth.py).
"""

import csv
import io
import random
from datetime import date, timedelta

from dotenv import load_dotenv

load_dotenv(override=True)

from box_sdk_gen import CreateFolderParent, UploadFileAttributes, UploadFileAttributesParentField  # noqa: E402

from app import box_auth  # noqa: E402


def synth_sales_csv(rows: int = 6000, seed: int = 7) -> bytes:
    """12 full weeks of Q3 orders. Story: North America is biggest, APAC grows fastest."""
    rnd = random.Random(seed)
    regions = {"North America": 1.0, "EMEA": 0.85, "APAC": 0.7, "LATAM": 0.45}
    growth = {"North America": 0.08, "EMEA": 0.05, "APAC": 0.75, "LATAM": 0.15}
    products = {"Analytics": 1200, "Storage": 650, "Security": 900, "Workflow": 480}
    start = date(2026, 7, 6)  # a Monday: exactly 12 full weeks, no partial edges
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["order_id", "order_date", "region", "product", "units", "unit_price", "revenue"])
    for i in range(rows):
        day = rnd.randrange(84)
        region = rnd.choices(list(regions), weights=list(regions.values()))[0]
        product = rnd.choice(list(products))
        units = max(1, int(rnd.gauss(8, 3) * (1 + growth[region] * day / 83)))
        price = round(products[product] * rnd.uniform(0.85, 1.15), 2)
        w.writerow([f"ORD-{100000 + i}", (start + timedelta(days=day)).isoformat(),
                    region, product, units, price, round(units * price, 2)])
    return buf.getvalue().encode()


def main() -> None:
    box, root = box_auth.client(), box_auth.folder_id()
    items = lambda fid: box.folders.get_folder_items(fid).entries  # noqa: E731

    def ensure_folder(name: str) -> str:
        for e in items(root):
            if e.type == "folder" and e.name == name:
                return e.id
        return box.folders.create_folder(name, CreateFolderParent(id=root)).id

    incoming, reviewed = ensure_folder("Incoming"), ensure_folder("Reviewed")
    for e in items(reviewed):  # clean slate
        if e.type == "file":
            box.files.delete_file_by_id(e.id)
        else:
            box.folders.delete_folder_by_id(e.id, recursive=True)
    for e in items(root):  # stray files at the top level
        if e.type == "file":
            box.files.delete_file_by_id(e.id)
    for e in items(incoming):
        if e.type == "file" and e.name == "q3-sales.csv":
            box.files.delete_file_by_id(e.id)

    data = synth_sales_csv()
    box.uploads.upload_file(
        UploadFileAttributes(name="q3-sales.csv", parent=UploadFileAttributesParentField(id=incoming)),
        io.BytesIO(data),
    )
    print(f"Box folder {root} reset: Incoming/q3-sales.csv ({len(data) // 1024} KB), Reviewed/ empty")


if __name__ == "__main__":
    main()
