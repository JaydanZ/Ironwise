# Ironwise

Reps and workouts, guided by AI intelligence. https://ironwise.net/

Answer five questions and Ironwise builds a weekly program with sets, reps and coaching tips. Save it, edit it, log your sessions against it, and track PRs, strength trends and streaks. You can try the generator without an account (rate limited).

Still in active development.

## Features

### Landing page

- Animated hero: a WebGL dot field in lime, aqua, purple and deep blue that shimmers, reacts to the cursor and pauses when offscreen. Falls back to a static pattern without WebGL, and holds still with reduced motion.
- Coded previews of the Home and Training screens, plus working demos of set logging and the strength trend chart (sample data).

### AI program generation

- OpenAI model via LangChain, with output parsed into a strict Pydantic schema and retried once if invalid.
- Spreads rest days through the week when you train fewer than six days.
- Choose weightlifting, calisthenics or a hybrid of both, and a gym or home workout. For home workouts, pick the equipment you own and the program only uses exercises it allows.
- Runs as a background job on Amazon SQS, so refreshes, closed tabs or server restarts don't lose your program.
- Logged-in users see in-progress programs across devices and can save them to their account.

### Building and editing programs

- Create programs from scratch or edit saved ones: days, exercises, sets, reps and weekday order.
- Mobile-friendly editor with a pinned header and save button.
- Paginated, searchable program list on your profile.

### Logging workouts

- Log weight and reps set by set, with your last performance shown for each exercise.
- A focused phone layout that shows one exercise at a time: log each set with large weight and reps controls and one done button, and move to the next exercise automatically. Press and hold the next exercise to jump to any other. Swipe left or right to move through the exercises in order.
- Exercise illustrations on the phone layout, with a placeholder for exercises that have no drawing.
- Choose kg or lb for each exercise, remembered for next time, with conversion for comparisons.
- Drafts saved locally so a refresh doesn't lose a session.
- End-of-session summary with your logged sets and best set for each exercise.

### Progress tracking

- Home week strip showing done, missed and upcoming days.
- Personal records ranked by estimated one-rep max (Epley).
- Per-exercise strength trend chart.
- Streak that only counts scheduled days.
- Searchable workout history.

### Weekly reports

- Every Friday, a report on your past week: sessions done against your plan, missed days, skipped exercises, lifts that improved or dropped, new records and volume against your 4-week average.
- Coaching notes from an AI trainer persona, built from those numbers. The model never supplies a figure.
- A lighter-week suggestion when four full weeks pile up, several lifts dip, or most lifts stall.
- A home card when the report is ready, and a report page with a per-exercise strength chart.

### Accounts and security

- JWT access tokens with Redis-backed refresh tokens, revoked on logout.
- Argon2id password hashing, with legacy bcrypt hashes upgraded on login.
- Breached-password check via Have I Been Pwned (k-anonymity).
- Account lockout after repeated failed logins, without revealing which accounts exist.
- Password reset by emailed six-digit code (Resend).
- Login and sign-up screens on the landing page's animated dot field, with a show-password toggle.
- Per-route rate limiting with SlowAPI plus Nginx `limit_req`.
- Locked-down CORS and auth middleware on all non-public routes.

## Tech stack

**Frontend:** React 19, Vite, TypeScript, WebGL, TanStack Router, TanStack Form, Redux Toolkit / RTK Query, Axios, Tailwind CSS, shadcn/ui (Radix UI), Evil Charts (Apache ECharts), Motion, Lucide, React Icons, Vitest, Testing Library, happy-dom, ESLint, Prettier, pnpm

**Backend:** Python, FastAPI, Uvicorn, Pydantic, LangChain, OpenAI, Supabase (PostgreSQL), Redis, Amazon SQS (boto3), PyJWT, argon2-cffi, bcrypt, SlowAPI, Resend, HTTPX, pytest, fakeredis, moto

**Infrastructure:** Docker Compose (with ElasticMQ as local SQS), Terraform (AWS), Amazon EventBridge Scheduler (weekly reports), Amazon S3 (exercise illustrations), Nginx, GitHub Actions (Supabase migrations on `main`)

## Credits

Exercise illustrations: [Open Exercise Art](https://github.com/AlexMollard/Open-Exercise-Art) / Alex Mollard, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Colours changed.
