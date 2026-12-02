
from app.data.contracts import RankedResult


def build_persistable_ranked_result(
    ranked_result: RankedResult,
) -> dict:
    payload = ranked_result.model_dump(
        mode="json",
        by_alias=True,
    )

    persisted_items = []

    for item in payload["items"]:
        restaurant = item["restaurant"]
        restaurant_id = restaurant["id"]

        if restaurant_id.startswith("google:"):
            persisted_items.append({
                "restaurant": {
                    "id": restaurant_id,
                },
            })
        else:
            persisted_items.append(item)

    payload["items"] = persisted_items

    return payload
