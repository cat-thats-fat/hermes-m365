import httpx
import pytest

from hermes_m365.errors import M365Error
from hermes_m365.graph import Graph


@pytest.mark.parametrize(
    "request_id,expected",
    [
        ("12345678-abcd-1234-abcd-123456789abc", "12345678-abcd-1234-abcd-123456789abc"),
        ("SYNTHETIC secret URL?sig=SECRET", None),
    ],
)
def test_error_retains_only_sanitized_request_id(request_id, expected):
    graph = Graph(
        lambda: "synthetic",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                403,
                headers={"request-id": request_id},
                json={"error": {"message": "DO NOT ECHO BODY"}},
            )
        ),
    )
    try:
        with pytest.raises(M365Error) as error:
            graph.get("/me")
        assert error.value.result()["request_id"] == expected
        assert "DO NOT ECHO" not in str(error.value.result())
    finally:
        graph.close()
