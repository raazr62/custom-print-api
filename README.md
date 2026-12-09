# Custom Gift Print Store — Backend API & Mockup Engine

REST API and admin panel for a print-on-demand gift store. Customers design products (mugs, t-shirts, hoodies, caps, tote bags, cushions…) in the storefront editor, see realistic mockup previews rendered from Photoshop (PSD) templates, and order them with card (Paymob) or InstaPay / bank-transfer payment.

- **Storefront (Next.js):** separate repository
- **API base path:** `/api/`
- **Admin panel:** `/` (Django admin with the Unfold theme)

---

## Contents

- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Environment variables](#environment-variables)
- [Running the services](#running-the-services)
- [Mockup rendering (PSD pipeline)](#mockup-rendering-psd-pipeline)
- [API overview](#api-overview)
- [Authentication](#authentication)
- [Management commands](#management-commands)
- [Testing](#testing)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)

---

## Tech stack

| Area | Technology |
|---|---|
| Language / framework | Python 3.13, Django 5.2, Django REST Framework 3.16 |
| Auth | Simple JWT (with token blacklist), Google & Apple sign-in |
| Database | SQLite (local) or PostgreSQL (production), selected by `DB_ENGINE` |
| Background jobs | Celery 5 + Redis |
| Image / PSD processing | psd-tools, OpenCV, NumPy, Pillow |
| Payments | Paymob (cards), InstaPay / bank transfer (manual), Stripe (subscriptions) |
| Push notifications | Firebase Cloud Messaging (`firebase_admin`) |
| Admin UI | django-unfold, django-import-export, django-nested-admin, django-admin-sortable2 |
| Server | Gunicorn |

---

## Project structure

```
backend/
├── manage.py
├── requirements.txt
├── CELERY_SETUP.md            # Celery / Redis notes
├── project/                   # Django project package
│   ├── settings.py
│   ├── urls.py                # all apps are mounted under /api/, admin at /
│   ├── celery.py              # Celery app ("project")
│   ├── firebase.py            # FCM push notifications
│   └── unfold_config.py       # admin theme / sidebar
├── apps/
│   ├── user/                  # custom User, profiles, OTP, addresses, delivery areas, JWT auth
│   ├── social_auth/           # Google / Apple sign-in
│   ├── psd_management/        # products, PSD templates, mockup engine (see below)
│   ├── product_management/    # categories, product images, top selling, wishlist
│   ├── order_management/      # cart, checkout, orders, order tracking, shipping rates
│   ├── payment_management/    # Paymob payments, transactions, webhook
│   ├── subscription/          # subscription packages, Stripe checkout / webhook
│   ├── notification/          # device tokens, in-app & push notifications
│   ├── cms/                   # pages, FAQ
│   ├── system_setting/        # about, SMTP, social links, colours, bank / InstaPay details
│   ├── dashboard/             # admin dashboard
│   ├── seeders/               # `seed` management command
│   └── utils/                 # shared helpers, exceptions, Celery email task
├── templates/                 # admin and email templates
├── static/                    # admin static files
└── media/                     # uploads and generated files (not in git)
```

---

## Getting started

### Prerequisites

- Python 3.13
- Redis (only needed when Celery runs as a real worker, see [Running the services](#running-the-services))
- PostgreSQL (optional locally; SQLite is the default)

### Setup

```bash
git clone <repository-url> backend
cd backend

python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

Create a `.env` file in the project root (see [Environment variables](#environment-variables)), then:

```bash
python manage.py migrate
python manage.py seed               # initial users, settings, pages, FAQ, plans
python manage.py createsuperuser    # if you need your own admin account
python manage.py runserver
```

- API: http://127.0.0.1:8000/api/
- Admin: http://127.0.0.1:8000/

> **Firebase:** push notifications need a Firebase service-account file named `serviceAccountKey.json` in the project root. It is a secret: never commit it. Ask a maintainer for the file.

> **Never point a local environment at the production database.** Use SQLite or a local PostgreSQL.

---

## Environment variables

Settings are read from `.env` (via `python-dotenv` / `python-decouple`). Never commit `.env`.

### Core

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | yes (production) | Django secret key |
| `DEBUG` | no (default `True`) | `False` in production |
| `DB_ENGINE` | no (default `sqlite`) | `sqlite` or `postgres` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | when `DB_ENGINE=postgres` | PostgreSQL connection (`DB_HOST` defaults to `localhost`, `DB_PORT` to `5432`) |

### Celery / Redis

| Variable | Default | Description |
|---|---|---|
| `CELERY_BROKER_URL` | `redis://127.0.0.1:6379/0` | Broker |
| `CELERY_RESULT_BACKEND` | `redis://127.0.0.1:6379/0` | Result backend |
| `CELERY_TASK_ALWAYS_EAGER` | same as `DEBUG` | `True` runs tasks inline, without a worker |
| `CELERY_TASK_EAGER_PROPAGATES` | `True` | Raise task errors when running eagerly |

### Social login

| Variable | Description |
|---|---|
| `GOOGLE_CLIENT_ID`, `GOOGLE_SECRET_KEY`, `GOOGLE_OAUTH_AUD_ID` | Google sign-in |
| `APPLE_CLIENT_IDS` | Comma-separated Apple client IDs |

### Payments

| Variable | Description |
|---|---|
| `PAYMOB_API_KEY`, `PAYMOB_PUBLIC_KEY`, `PAYMOB_SECRET_KEY` | Paymob credentials |
| `PAYMOB_HMAC_SECRET` | Verifies Paymob callbacks |
| `PAYMOB_INTEGRATION_ID`, `PAYMOB_IFRAME_ID` | Paymob card integration |
| `PAYMOB_BASE_URL` | Default `https://accept.paymob.com` |
| `PAYMOB_RETURN_URL`, `PAYMOB_CALLBACK_URL` | Where Paymob sends the customer / the webhook |
| `PAYMOB_USE_PAYMENT_LINK` | Default `True` |
| `PAYMOB_MOCK` | `True` to fake Paymob calls in development |
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | Stripe (subscriptions) |

### Other services

| Variable | Description |
|---|---|
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | SMTP (Gmail, port 587, TLS) |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Cloudinary |
| `PSD_PUBLIC_PREVIEW_EXCLUDE_LAYER_NAMES` | Optional extra PSD layer names hidden in public previews |

### Optional mockup settings

These have defaults and normally don't need setting (add them to `settings.py` to change them):

| Setting | Default | Description |
|---|---|---|
| `BAKED_VIEWS_ENABLED` | `True` | Render mockups from baked views (see below) |
| `BAKED_VIEW_MEMORY_MB` | `512` | Baked views kept in memory per worker process |

> `ALLOWED_HOSTS`, `CORS` and `CSRF_TRUSTED_ORIGINS` are set in `project/settings.py`, not from `.env`. With `DEBUG=True` every host is allowed; for `DEBUG=False`, put the real domains there before deploying.

---

## Running the services

| Service | Command | Needed for |
|---|---|---|
| Django | `python manage.py runserver` | everything |
| Redis | `redis-server` (or `docker run -d -p 6379:6379 redis:alpine`) | the Celery worker |
| Celery worker | `celery -A project worker --loglevel=info` | emails, PSD mesh extraction, previews, baked views |

On Windows add `--pool=solo` to the Celery command.

With `DEBUG=True`, Celery tasks run inline by default (`CELERY_TASK_ALWAYS_EAGER`), so Redis and the worker are optional during development. See [CELERY_SETUP.md](CELERY_SETUP.md) for details.

---

## Mockup rendering (PSD pipeline)

The core feature: each product has one or more PSD templates (`ProductPSD`), each one a view of the product (front, back, an angle of a mug…). The customer's design is placed into the PSD's design smart object and rendered as a realistic mockup.

### Uploading a template (admin)

1. Create a **Product** and add its PSD files, with `order` setting the order of the views.
2. After saving, Celery tasks (`apps/psd_management/tasks.py`, started by `signals.py`):
   - extract the smart-object mesh into `mesh_json`,
   - render the admin preview and the public preview (product without the design area),
   - **bake** the view for fast rendering.

### Rendering

`services/mockup_cache.py → render_mockup()`:

1. **Cache:** the output file name is a hash of the PSD, the design bytes, the placement options and the code version. An identical request returns the saved JPEG from `media/generated/` without rendering.
2. **Baked view** (`services/baked_view.py`): everything that doesn't depend on the customer's design (the composited layers below the print, the mesh-warp lookup table, masks) is stored once per PSD in `media/baked_views/`. A render is then one remap per design layer plus blending: 2–5× faster than parsing the PSD, with pixel-identical output.
3. **Fallback** to `services/mockup_engine.py → MockupEngine`, which renders straight from the PSD. It is used when a PSD can't be baked (a `.nobake` marker records why), for `use_mask=false`, or when a baked render fails.

Baked views rebuild themselves when the PSD file, its `mesh_json` or the rendering code changes. Old files are removed automatically.

### Authoring PSD templates

- The design layer must be a **smart object**. Layers whose names contain *background*, *shadow* or *highlight* are treated as part of the product photo.
- The smart object's **mesh warp** defines how the design wraps the product, and its **layer mask** limits the print area (cut out handles and edges here).
- The design is fitted with **fill** by default: it covers the print area and is center-cropped.
- **Blend mode:** *Multiply* keeps the product's shading without darkening the photo too much; *Linear Burn* darkens dark colours strongly. With both, white prints as "no ink".

### Mockup endpoints

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/products/preview-psd/<product_id>/` | Render every view of a product. Form fields: `front_image`, `back_image` (PNG, JPEG or WebP) |
| POST | `/api/products/generate-mockup/<psd_id>/` | Render one view (editor thumbnail). Field `image`; optional `fit_mode`, `scale`, `offset_x`, `offset_y`, `use_mask` |
| GET | `/api/products/mockup/<product_id>/` | Mockup data of a product |

---

## API overview

All endpoints are under `/api/`.

| App | Endpoints |
|---|---|
| **user** | `signup/`, `signin/`, `signout/`, `change-password/`, `send-otp/`, `resend-otp/`, `verify-otp/`, `reset-password/`, `avatar-update/`, `profile-update/`, `profile-get/`, `addresses/`, `addresses/<id>/`, `addresses/<id>/default/`, `delivery-areas/`, `token/refresh/`, `token/verify/` |
| **social_auth** | `social/auth/` |
| **psd_management** | `products/`, `products/<id>/`, plus the [mockup endpoints](#mockup-endpoints) |
| **product_management** | `products/top-selling/`, `wishlist/`, `wishlist/<product_id>/` |
| **order_management** | `cart/`, `cart/add/`, `cart/items/<item_id>/`, `orders/checkout/`, `orders/`, `orders/<order_id>/`, `orders/track/<order_number>/`, `shipping-rates/`, `shipping-rates/<region>/` |
| **payment_management** | `payments/initiate/`, `payments/verify/`, `payments/webhook/`, `payments/transactions/`, `payments/transactions/<trx_id>/` |
| **subscription** | `subscription/packages/`, `stripe/checkout/`, `stripe/webhook/`, `current/subscription/`, `cancel/subscription/` |
| **notification** | `device-token/`, `test-push/`, `notification-list/`, `mark-read/<id>/`, `mark-all-read/`, `last-30-days/`, `delete/<id>/`, `delete-all/` |
| **cms** | `pages/` |
| **system_setting** | `about-system/`, `bank-info/` (bank / InstaPay details for checkout) |

### Orders

- **Statuses:** `pending_payment` → `processing` → `out_for_delivery` → `delivered`, or `cancelled`. Every change is kept in `OrderStatusHistory`.
- **Payment methods:**
  - `paymob`: card payment, confirmed by the Paymob webhook (HMAC-verified).
  - `instapay`: InstaPay / bank transfer. The customer uploads a screenshot and transaction number, and an admin confirms the payment.
- **Print files vs mockups:** each order item stores the customer's uploaded design (the print file) and the generated mockups (for display only).

---

## Authentication

- **JWT** (`djangorestframework-simplejwt`): send `Authorization: Bearer <access token>`. Refresh with `token/refresh/`; tokens are blacklisted on sign-out.
- **Client type:** clients send `X-Client-Type: web` or `X-Client-Type: mobile` (default `web`). `apps.user.middleware.ClientTypeMiddleware` exposes it to views as `request.client_type`.
- **Social login:** Google and Apple ID tokens are verified in `social_auth`.
- **OTP:** e-mail OTPs for verification and password reset. Emails are sent by the Celery task `apps.utils.tasks.send_email_task`.

---

## Management commands

```bash
# Seed initial data (all seeders, or only the named ones)
python manage.py seed
python manage.py seed users system_setting smtp social_media system_color page faq subscription

# Regenerate PSD preview images (by default only blank or missing ones)
python manage.py regenerate_psd_previews
python manage.py regenerate_psd_previews 12 15 --dry-run
python manage.py regenerate_psd_previews --all
```

---

## Testing

```bash
python manage.py test                     # all apps
python manage.py test apps.psd_management # one app
```

Tests create a separate test database. The mockup tests use a real mug PSD fixture (`apps/psd_management/test_data/mug_cylinder.psd`) and check that baked views render exactly what `MockupEngine` renders.

---

## Deployment

Typical production setup: **Gunicorn** behind Nginx, **PostgreSQL**, **Redis** and a **Celery worker**.

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput

gunicorn project.wsgi:application --bind 127.0.0.1:8000 --workers 3
celery -A project worker --loglevel=info
```

Checklist:

- `DEBUG=False`, a strong `SECRET_KEY`, `DB_ENGINE=postgres`.
- Real domains in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` (`project/settings.py`, currently placeholders such as `yourdomain.com`). The `DEBUG=False` branch also needs a `CORS_ALLOWED_ORIGINS` list with the storefront's domain: it isn't defined yet, so browsers would block cross-origin requests.
- `serviceAccountKey.json` present on the server, outside version control.
- **Web and Celery processes must share the same `media/` directory** (PSDs, previews, baked views and generated mockups live there).
- `media/generated/` and `media/baked_views/` are caches: they can be deleted safely and are rebuilt on demand.
- **Restart Gunicorn and Celery after every deploy.** Pulling code doesn't reload running Python processes.
- Each Gunicorn worker keeps up to `BAKED_VIEW_MEMORY_MB` (512 MB) of baked views in memory; size workers and RAM accordingly.

---

## Troubleshooting

| Problem | What to check |
|---|---|
| Emails / previews / mesh data never appear | Is Redis running and the Celery worker started? With `DEBUG=True` tasks run inline unless `CELERY_TASK_ALWAYS_EAGER=False`. |
| Mockups render slowly | Look in `media/baked_views/`: each PSD should have a `psd_<id>_….npz`. A `.nobake` file contains the reason baking failed (the PSD then renders the slower way). |
| A new PSD still shows old mockups | The PSD file must actually be replaced (new name or contents); caches are keyed on the file. Restart workers after code changes. |
| Design missing or blank on the product | The design layer must be a smart object with a mesh warp; check its layer mask and name (not *background*, *shadow* or *highlight*). |
| Print looks too dark | The design layer's blend mode; prefer *Multiply* over *Linear Burn*. |
| `firebase_admin` errors at start | `serviceAccountKey.json` is missing from the project root. |
