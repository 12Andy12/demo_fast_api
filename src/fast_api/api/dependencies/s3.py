from typing import Annotated

from fastapi import Depends, Request

from fast_api.clients.s3_storage import S3Storage


def get_s3_storage(request: Request) -> S3Storage:
    return request.app.state.s3_storage


CurrentS3Storage = Annotated[S3Storage, Depends(get_s3_storage)]
