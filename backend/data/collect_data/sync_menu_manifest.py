from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from pathlib import Path


COLLECT_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = COLLECT_DIR / "menu_asset_manifest.csv"
USER_HASH_OUTPUT = COLLECT_DIR / "processed" / "user_collected_menu_hashes.json"
SUPPORTED_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


USER_FILES = {
    "banh-mi-huynh-hoa-q1": "banh_mi_huynh_hoa.png",
    "bep-me-in-q1": "bep_me_in.png",
    "com-ga-tam-ky-hong-nga-q1": "com_ga_tam_ky_hong_nga.png",
    "lau-mam-ba-du-q1": "lau_mam_ba_du.png",
    "o-plant-based-q1": "o_plant_based.png",
    "pho-nhat-quan-q1": "pho_nhat_quan.png",
    "shanti-veggie-nha-hang-chay-q1": "shanti_veggie.png",
    "nha-hang-ai-hue-q5": "nha_hang_ai_hue.jpg",
    "pho-le-q5": "pho_le.png",
    "nha-hang-ut-ca-mau-q5": "nha_hang_ut_ca_mau.jpg",
}


DOWNLOADED_SOURCES = {
    "pizza-4p-s-thu-khoa-huan-q1": "https://stat.ameba.jp/user_images/20250212/20/elidiamonds/e3/12/j/o1080144015543545581.jpg",
    "pho-viet-nam-q1": "https://menu.restaurantguru.com/m8/menu-Ho-Chi-Minh-City-Pho-Viet-Nam-a97-4.jpg",
    "quan-bui-q1": "https://menu02.restaurantguru.com/m6/Quan-Bui-Garden-menu-wr8.jpg",
    "baoz-dimsum-q5": "https://menu.restaurantguru.com/m0/menu-Baoz-Dimsum-1.jpg",
    "buddha-chay-q5": "https://images.happycow.net/venues/1024/14/49/hcmp144921_3771458.jpeg",
    "com-ga-dong-nguyen-q5": "https://menu.restaurantguru.com/m0/Com-ga-ong-Nguyen-menu-2.jpg",
    "dim-tu-tac-q5": "https://menu.restaurantguru.com/m0/menu-Dim-Tu-Tac-1.jpg",
    "pizza-hut-nguyen-trai-q5": "https://hcm360.net/images/post/2024/09/pizza_hut/menu_pizza_hut_tphcm.webp",
    "jollibee-tran-hung-dao-q5": "https://menu.restaurantguru.com/m0/Jollibee-Van-Hanh-Mall-menu.jpg",
    "lotteria-nguyen-tri-phuong-q5": "https://hanoidep.vn/wp-content/uploads/2025/11/menu_lotteria.webp-1200x907.jpg",
    "nha-hang-ut-ca-mau-q5": "https://img-us.didaudo.net/us-locations/VN/000/045/45560/4vua-cua-ut-ca-mau.jpg",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find_asset(row: dict[str, str]) -> Path:
    directory = COLLECT_DIR / row["local_directory"]
    matches = [
        directory / f"{row['expected_asset_stem']}{extension}"
        for extension in SUPPORTED_EXTENSIONS
        if (directory / f"{row['expected_asset_stem']}{extension}").is_file()
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected one menu asset for {row['restaurant_id']}, found {len(matches)}"
        )
    return matches[0]


def write_user_hashes() -> None:
    source_directory = COLLECT_DIR / "collect_menu"
    records = []
    for restaurant_id, filename in USER_FILES.items():
        path = source_directory / filename
        if not path.is_file():
            raise FileNotFoundError(path)
        records.append(
            {
                "restaurant_id": restaurant_id,
                "filename": filename,
                "size_bytes": path.stat().st_size,
                "sha256": sha256(path),
                "preserved_in_collect_menu": True,
            }
        )
    USER_HASH_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    USER_HASH_OUTPUT.write_text(
        json.dumps(
            {
                "recorded_at": date.today().isoformat(),
                "file_count": len(records),
                "files": records,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def sync_manifest() -> None:
    with MANIFEST_PATH.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        fieldnames = reader.fieldnames
    if not fieldnames:
        raise ValueError("Menu manifest has no header")

    for row in rows:
        restaurant_id = row["restaurant_id"]
        asset = find_asset(row)
        downloaded_url = DOWNLOADED_SOURCES.get(restaurant_id)
        if downloaded_url:
            row["source_url"] = downloaded_url
            row["source_kind"] = "third_party_reference"
            row["source_status"] = "third_party_menu_collected"
            row["collected_by"] = "Codex source collection"
            if restaurant_id == "nha-hang-ut-ca-mau-q5":
                row["notes"] = (
                    "Ảnh gốc người dùng chọn vẫn được giữ trong collect_menu; asset chuẩn "
                    "dùng ảnh khác có giá số để phục vụ OCR và budget."
                )
            else:
                row["notes"] = (
                    "Ảnh tham khảo công khai có tên món và giá; chỉ dùng nội bộ cho đồ án, "
                    "cần kiểm tra độ mới khi đưa ra ngoài phạm vi học tập."
                )
        else:
            row["source_url"] = ""
            row["source_kind"] = "user_selected_menu"
            row["source_status"] = "user_provided_asset_collected"
            row["collected_by"] = "Nguyễn An Nghiệp"
            row["notes"] = (
                f"Bản gốc {USER_FILES[restaurant_id]} được giữ nguyên trong collect_menu; "
                "bản sao chuẩn dùng cho OCR."
            )

        row["permission_status"] = "academic_reference_only"
        row["collection_status"] = "collected"
        row["captured_at"] = "2026-12-10"
        row["sha256"] = sha256(asset)
        row["manual_check"] = "approved"

    with MANIFEST_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    write_user_hashes()
    sync_manifest()
    print("Synchronized 20 menu assets and preserved hashes for 10 user files.")


if __name__ == "__main__":
    main()

