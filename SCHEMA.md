# reel-catalog schema

Every file is public and free of secrets. Releases are immutable; only channel
pointers move.

## Channel pointer — `products/<product>/channels/<variant>/<channel>.txt`

Single line, the release id it currently points at:

```text
2026-07-17T0815Z
```

## Release metadata — `.../releases/<variant>/<release-id>/release.json`

```json
{
  "product": "reel-builder",
  "variant": "builder",
  "release": "2026-07-17T0815Z",
  "created_utc": "2026-07-17T08:15:03Z",
  "source": {
    "repo": "reelcommerce/reel-builder",
    "sha": "aa13df2",
    "workflow": "ci-release",
    "run_id": "123456789"
  },
  "architectures": {
    "arm64": { "env": "manifest.arm64.env" },
    "amd64": { "env": "manifest.amd64.env" }
  }
}
```

Each architecture entry references one or both artifact kinds:

- `"env": "manifest.<arch>.env"` — docker image pins (reel-docker, reel-builder).
- `"image": "image.<platform>.json"` — a flashable OS image (reel-os) or a shell installer (reel-shell).
- `"content": "content.json"` — an IPFS application (reel-app). No `architectures` entry.

`arm64` is the default fleet arch for cinema/builder OS stations. `amd64` is
the real arch for `reel-edge` (app_image). Clients that request a missing
arch fall back to `arm64` when present.

Shell products (`reel-shell`, variants `cinema`, `pos`, `commerce`, `display`)
do not publish docker pins. Each installer is an asset descriptor whose
platform key is one of `win-x64`, `darwin-x64`, `darwin-arm64`, `linux-x64`,
`linux-arm64`, `android-tv`, `android-mobile`. The file name is
`image.<platform>.json` and the JSON shape matches the OS-image manifest.

Application products (`reel-app`, the same variants) publish `content.json`
instead of an architecture map. `reel-web` builds the app. The shell loads it
from IPFS.

## Arch manifest — `.../manifest.<arch>.env`

Compose `--env-file` friendly. Each line is `KEY=repo@sha256:<digest>`:

```dotenv
# reel-builder / builder / arm64
BUILDER_SERVICE_IMAGE=reelcommerce/builder-service@sha256:<64hex>
DASHBOARD_SERVICE_IMAGE=reelcommerce/dashboard-service@sha256:<64hex>
DASHBOARD_UI_IMAGE=reelcommerce/dashboard-ui@sha256:<64hex>
```

Validation (enforced by `publish.py` and device `reel-release.sh`):

- every non-comment line matches `^[A-Z0-9_]+=.+@sha256:[a-f0-9]{64}$`
- at least one `*_IMAGE=` entry
- no secret-looking tokens

## Key owners — `products/<product>/keys/<variant>.json`

Optional. Declares a variant whose manifest is assembled from several
publishers, and which source repo owns each pin key:

```json
{
  "product": "reel-node",
  "variant": "node",
  "owners": {
    "BESU_IMAGE": "reelcommerce/reel-chain",
    "POSTGRES_IMAGE": "reelcommerce/reel-docker",
    "PREFECT_SERVER_IMAGE": "reelcommerce/reel-docker",
    "PREFECT_WORKER_IMAGE": "reelcommerce/reel-docker"
  }
}
```

When the file exists, `publish.py`:

- requires `--source-repo`, and refuses any incoming key that is undeclared or
  owned by another repo;
- carries every other declared key unchanged from the release the target
  channel points at (the baseline), so each publisher sends only its own keys;
- warns when a declared key has never been published;
- records `"assembly": {"baseline": "<id>", "architectures": {"<arch>":
  {"published": [...], "carried": [...]}}}` in `release.json`.

Two publishers racing on the same channel cannot drop each other's keys: the
catalog push of the slower one is rejected (non-fast-forward), and it must
republish on the new tip.

## OS-image manifest — `.../image.<arch>.json`

Describes a flashable OS image (product `reel-os`, `variant = <site-id>`). The
binary itself lives as a GitHub Release asset in `reelcommerce/reel-os`; the
catalog only records a pinned pointer to it:

```json
{
  "filename": "reel-os-site-beckenham-london-uk-20260717-1200.img.gz",
  "sha256": "<64hex>",
  "url": "https://github.com/reelcommerce/reel-os/releases/download/<tag>/<filename>",
  "bytes": 123456789,
  "tag": "site-beckenham-london-uk-20260717-1200"
}
```

Validation (enforced by `publish.py`):

- `filename` non-empty
- `sha256` matches `^[a-f0-9]{64}$`
- `url` begins with `https://`
- no secret-looking tokens

## Application manifest — `.../content.json`

The web application a `reel-shell` window loads. The bytes live on IPFS. The
catalog records the pin:

```json
{
  "cid": "bafyrei...",
  "ipns": "k51qzi5u...",
  "sha256": "<64hex>",
  "url": "https://ipfs.io/ipns/k51qzi5u.../"
}
```

`url` is optional. `cid` is CIDv0 (`Qm…`) or CIDv1 base32 (`b…`). `ipns` is
the name only, without a `/ipns/` prefix. `sha256` is the build tree digest.

## Promote — `reel catalog promote` (engine: `scripts/promote.py`)

Moves an existing channel pointer to an existing release id. Does **not**
create a new release directory or rebuild images. Preferred entrypoint is
the Reel CLI; the script is the catalog-side engine.

```bash
reel catalog promote \
  --product <product> --variant <variant> \
  --to-channel staging|stable \
  (--from-channel <channel> | --release-id <id>) \
  [--dry-run]

# Engine (CI / CLI implementation detail):
python3 scripts/promote.py \
  --catalog-root . \
  --product <product> --variant <variant> \
  --to-channel staging|stable \
  (--from-channel <channel> | --release-id <id>) \
  [--dry-run]
```

Rules:

- `--to-channel` must be `staging` or `stable` (CI Build owns `dev`; nightly owns `nightly`).
- Exactly one of `--from-channel` / `--release-id`.
- Target release must already exist under `products/<product>/releases/<variant>/<id>/`.
- Channel files may be comment-only placeholders; promote overwrites them with a single release-id line.
- Idempotent: if the target channel already points at the release id, exit 0.

Site binding (outside this repo): a lab/canary site keeps one `site_id`, stores
`channel` + Infisical env tag, and flips both when the pack is promoted. Real
cinema sites stay on `channel=stable` and only reconcile after `stable` moves.
