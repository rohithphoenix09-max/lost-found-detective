# Deployment notes

This project is a FastAPI server with a static HTML/CSS/JavaScript frontend. The same ZIP does not run as a complete application on both platforms: Vercel can run the FastAPI app as a Python Function, while the Netlify configuration here publishes only the static frontend.

## Vercel

1. Import the GitHub repository, or deploy the extracted **full project** directory with the Vercel CLI. The project root must contain `app/main.py`, `pyproject.toml`, `.python-version`, and `vercel.json`.
2. Add these environment variables in the Vercel project settings for Production and Preview:
   - `APP_SECRET_KEY`: a unique random value of at least 32 characters. Keep it in Vercel settings; never commit it.
   - `COOKIE_SECURE`: `1`.
   - `APP_STORAGE_DIR`: `/tmp/lost-found-detective` for a short-lived demo.
   - `CLIP_MODEL_ID` and `TEXT_MODEL_ID` are optional; the defaults are the real pretrained models.
3. Redeploy after adding variables. The first real match downloads model weights and may take a long time or exceed the function's memory/duration limits.

Vercel recognizes a FastAPI app at `app/main.py` and prefers `pyproject.toml` when it is present. The project routes only the `torch` package to PyTorch's official CPU index, which avoids both CUDA-sized wheels and the cross-index resolver failure from the previous deployment. The remaining packages come from PyPI. `vercel.json` raises the function duration to 300 seconds and excludes tests/docs from its bundle. The Python bundle has a 500 MB standard limit. If the CPU-only bundle still exceeds that, Vercel documents Large Functions up to 5 GB in beta; enable that only if the new bundle is under the beta limit.

`APP_STORAGE_DIR=/tmp/...` avoids writing into the read-only deployment package, but `/tmp` is temporary and local SQLite/uploads are not durable or shared between function instances. This is only suitable for a short demo. For persistent use, move the database and uploaded images to durable external services. The app accepts 5 MB images, while Vercel's default Function request-body limit is 4.5 MB; larger uploads need Vercel's supported larger-payload option or direct object-storage uploads.

## Netlify

`netlify.toml` selects `frontend/` as the publish directory. If you connect the GitHub repository, use the repository root as the base directory and leave the build command blank. The `frontend/_redirects` rule maps the app's `/static/...` asset URLs to the files in that publish directory.

For a manual Netlify Drop, use the separate `lost-found-detective-netlify-static.zip` package and upload its extracted contents. That package serves the UI only. Netlify does not run this FastAPI application from the provided Python source, so `/api/...` requests, login, reports, and matching need a separately hosted backend and a same-origin API proxy before those features work.

The current frontend uses same-origin session cookies and relative `/api/...` URLs. Do not point it at a different backend origin without configuring a secure proxy and reviewing cookie/CORS settings.

## Documentation

- [Vercel FastAPI guide](https://vercel.com/docs/frameworks/backend/fastapi)
- [Vercel Python runtime and bundle limits](https://vercel.com/docs/functions/runtimes/python)
- [Vercel Function limits](https://vercel.com/docs/functions/limitations)
- [Netlify publish directory and page-not-found guide](https://docs.netlify.com/resources/troubleshooting/page-not-found-error-guide/)
- [Netlify file-based configuration](https://docs.netlify.com/build/configure-builds/file-based-configuration/)
