from scripts.persistence.content_history import performance


def post(i, fmt, impressions, reactions=0):
    return {"post_id": f"r/post-{i}", "topic_id": f"tp-{i:012x}", "post_format": fmt, "category": "ai",
            "impressions": impressions, "reactions": reactions}


def test_groups_are_compared_only_with_enough_real_measurements():
    hist = [post(i, "infographic", 1000, 30) for i in range(5)] + [post(9, "text_post", 50000, 4000)]
    out = performance(hist + [post(20, "video", None)], {}, 5)
    assert out["measured_posts"] == 6
    assert out["by_format"]["infographic"] == {"posts": 5, "status": "measured", "median_impressions": 1000,
                                               "median_engagement_rate": 0.03}
    assert out["by_format"]["text_post"] == {"posts": 1, "status": "insufficient_data"}   # one viral post is no trend
    assert "video" not in out["by_format"]                                                 # unmeasured: nothing invented


def test_no_measurements_says_so():
    assert performance([post(1, "infographic", None)], {}, 5)["status"] == "no_measurements"
