"""In-memory bucket used by upload API tests."""

from google.api_core.exceptions import Forbidden, NotFound


class Bucket:
    def __init__(self):
        self.objects = {}
        self.calls = []
        self.fail_writes = False
        self.fail_deletes = False

    def blob(self, key):
        bucket = self

        class Blob:
            def upload_from_string(self, data, **kwargs):
                if bucket.fail_writes:
                    raise Forbidden("private provider details")
                assert kwargs["if_generation_match"] == 0
                assert key not in bucket.objects
                bucket.calls.append((key, kwargs["content_type"], self.cache_control))
                bucket.objects[key] = data

            def download_as_bytes(self, **kwargs):
                if key not in bucket.objects:
                    raise NotFound("missing")
                return bucket.objects[key]

            def delete(self, **kwargs):
                if bucket.fail_deletes:
                    raise Forbidden("private provider details")
                if key not in bucket.objects:
                    raise NotFound("missing")
                del bucket.objects[key]

        return Blob()
