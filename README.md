# WACD Facebook Page Archiver

A lightweight, self-hosted replacement for PageFreezer that archives the WACD
Facebook page daily and stores tamper-evident records for Public Records Act
(PRA / RCW 42.56) compliance.

**Estimated annual cost: $0**

---

## How it works

1. A Python script (`fb_archiver.py`) calls the Facebook Graph API once per day.
2. It captures every post, comment, reply, and associated metadata.
3. The output is a timestamped JSON file with a SHA-256 content hash.
4. A `manifest.jsonl` file maintains a running chain-of-custody log.
5. Each daily snapshot is committed to a Git repository, providing cryptographic
   proof of what existed on each day — including proof that nothing was deleted
   between snapshots.

When a PRA request arrives, run `pra_search.py` to generate a plain-text report
in minutes.

---

## Legal basis

Washington State law treats all content published and received by an agency on
social media in connection with agency business as public records under
Chapter 40.14 RCW. As a quasi-municipal corporation, WACD is subject to the
Public Records Act (RCW 42.56) and must be able to produce social media records
in response to requests. This tool provides that capability at no recurring cost.

---

## Files

| File | Purpose |
|------|---------|
| `fb_archiver.py` | Daily polling script — run this to capture a snapshot |
| `pra_search.py` | PRA response tool — search the archive by date and/or keyword |
| `.env` | Your credentials (never commit this to Git) |
| `.env.example` | Template showing required credential format |
| `archive/` | Folder containing all snapshots and the manifest |
| `.github/workflows/daily_archive.yml` | GitHub Actions automation (optional) |

---

## One-time setup

### Step 1: Create a Meta Developer App

1. Go to https://developers.facebook.com/ and log in with the Facebook account
   that administers the WACD page.
2. Click **My Apps → Create App**.
3. On the **App details** screen, give the app a name (e.g. `WACD_Archiver`) and
   enter a contact email. Click **Next**.
4. On the **Use cases** screen, scroll down and select
   **"Manage everything on your Page"**. Click **Next**.
5. On the **Business** screen, select **"I don't want to connect a business
   portfolio yet"**. Click **Next**.
6. The **Requirements** screen will say "No requirements identified." Click **Next**.
7. Review the **Overview** screen and click **Create app**. Facebook will ask you
   to re-enter your password.
8. You are now on the app Dashboard. In the left sidebar, click **Use cases**,
   then click the customize/manage button next to "Manage everything on your Page."
   Scroll through the permissions list and click **+ Add** next to:
   - `pages_read_engagement`
   - `pages_read_user_content`

   (`pages_show_list` is already included by default.)

9. In the left sidebar, click **Publish**. You will be asked for a Privacy Policy
   URL — enter your organization's website URL. Click **Publish** to take the app
   live. This is required to access the feed endpoint.

10. Go to **App Settings → Basic** and note your **App ID** and **App Secret**.
    Store both in your password manager. The App Secret must be treated like a
    password — never share it or commit it to Git.

---

### Step 2: Get a permanent Page Access Token

This is a three-call process. Build each command in a text editor first, substitute
the values, then copy the completed command into PowerShell. Never paste a token
directly into a command you are still building.

**PowerShell will display a "Security Warning: Script Execution Risk" prompt for
each curl call. Type Y and press Enter to continue.**

#### Call 1: Get a short-lived user token

1. Go to https://developers.facebook.com/tools/explorer/YOUR_APP_ID/
   (replace YOUR_APP_ID with your actual App ID).
2. Confirm **WACD_Archiver** is selected in the Meta App dropdown.
3. Verify these three permissions are listed under Permissions:
   - `pages_show_list`
   - `pages_read_engagement`
   - `pages_read_user_content`

   If any are missing, add them via the "Add a Permission" dropdown.
4. Click **Generate Access Token** and authorize when prompted.
5. Change the query field from `me?fields=id,name` to `me/accounts` and
   click **Submit**.
6. In the JSON response, find the entry for your page. Copy the `access_token`
   value — this is your short-lived user token. Save it temporarily in your
   text editor.

#### Call 2: Exchange for a long-lived user token

In your text editor, write out this command and replace both placeholders with
your actual values before copying it to PowerShell:

```
curl "https://graph.facebook.com/v21.0/oauth/access_token?grant_type=fb_exchange_token&client_id=YOUR_APP_ID&client_secret=YOUR_APP_SECRET&fb_exchange_token=YOUR_SHORT_LIVED_TOKEN" | Select-Object -ExpandProperty Content | Out-File longtoken.txt
```

After running this in PowerShell, open `longtoken.txt`. It contains a JSON object
with a new `access_token` value. Copy that token — this is your long-lived user
token (valid ~60 days). Save it in your text editor.

#### Call 3: Get the permanent Page Access Token

In your text editor, write out this command and replace the placeholder:

```
curl "https://graph.facebook.com/v21.0/YOUR_PAGE_ID?fields=access_token&access_token=YOUR_LONG_LIVED_USER_TOKEN" | Select-Object -ExpandProperty Content | Out-File pagetoken.txt
```

Replace `YOUR_PAGE_ID` with your numeric Facebook Page ID (visible in the
`me/accounts` response from Call 1 as the `"id"` field next to your page name).

After running this in PowerShell, open `pagetoken.txt`. It contains your
**permanent Page Access Token** — this token does not expire as long as the
WACD_Archiver app remains active and published.

---

### Step 3: Install Python dependencies

```powershell
pip install requests python-dotenv
```

---

### Step 4: Create the .env file

Create a file named `.env` (no name before the dot) in the project folder.
In Notepad++, use **Save As**, set file type to "All files (*.*)", and type
`.env` as the filename.

The file should contain:

```
FB_PAGE_ID=your_numeric_page_id_here
FB_PAGE_ACCESS_TOKEN=your_permanent_page_token_here
ARCHIVE_DIR=.\archive
```

**Never commit `.env` to Git.** It is listed in `.gitignore` to prevent this.

---

### Step 5: Test the archiver

```powershell
python fb_archiver.py
```

You should see output like:

```
INFO  Fetching posts from page 103943697818611 …
INFO  Found 510 posts. Fetching comments …
INFO  [1/510] ...
...
INFO  Done. 510 posts, 110 total comments archived.
```

An `archive\` folder will be created containing a timestamped JSON snapshot and
`manifest.jsonl`.

---

## Responding to a PRA request

All commands below are run from PowerShell in the project folder.

### Search by date range

```powershell
python pra_search.py --start 2024-01-01 --end 2024-03-31 --output pra_response.txt
```

### Search by keyword

```powershell
python pra_search.py --keyword "wetlands" --output pra_response.txt
```

### Combined search

```powershell
python pra_search.py --start 2024-01-01 --end 2024-12-31 --keyword "grant" --output pra_response.txt
```

Open `pra_response.txt` in any text editor. The report includes agency header,
generation timestamp, snapshots searched, date range, keyword filter, and for
each matching post: ID, date, permalink URL, full text, and complete comment
thread.

This file is suitable for direct attachment to a PRA response.

---

## Archive structure

```
archive\
  wacd_fb_20260623_184516.json   ← daily snapshot
  wacd_fb_20260624_060012.json
  ...
  manifest.jsonl                 ← chain-of-custody log (one line per snapshot)
```

Each snapshot JSON file contains:

- `schema_version` — format version
- `agency` — WACD
- `page_id` — Facebook page ID
- `captured_at_utc` — ISO-8601 timestamp of capture
- `graph_api_version` — API version used
- `post_count` — number of posts captured
- `total_comments` — number of comments captured
- `content_sha256` — SHA-256 hash of post content (proof of integrity)
- `posts[]` — full post and comment data

The `manifest.jsonl` file contains one JSON line per snapshot, recording the
filename, capture timestamp, counts, and content hash. This is the
chain-of-custody document referenced in PRA response reports.

---

## Proving a comment was not deleted

If a requestor claims a comment was deleted between date A and date B:

1. Run: `python pra_search.py --start DATE_A --end DATE_B --output response.txt`
2. The report will show the comment present in snapshots across that period.
3. The Git commit history, with cryptographic commit hashes, proves the record
   was not altered between captures.

The SHA-256 hash embedded in each snapshot makes retroactive alteration of the
archive computationally infeasible.

---

## Automation

The project includes a GitHub Actions workflow (`.github/workflows/daily_archive.yml`)
that runs the archiver at 6:00 AM UTC daily and commits each snapshot back to the
repository. This provides off-site backup and a tamper-evident commit history.

**Automation setup requires coordination with your IT staff** to:
- Create a private GitHub repository
- Configure repository secrets (`FB_PAGE_ID`, `FB_PAGE_ACCESS_TOKEN`)
- Establish a shared network location for PRA search output accessible to
  executive staff
- Schedule local runs via Windows Task Scheduler if preferred over GitHub Actions

---

## Notes and limitations

- The Graph API does not return posts or comments deleted *before* the archiver
  first ran. The archiver should be started as soon as possible to maximize
  historical coverage.
- The archiver captures posts and public comments. Facebook Messenger (private
  messages) is not captured and requires separate handling.
- Visual/rendered page snapshots are not captured — only structured data. For
  most PRA purposes involving post and comment content, structured data is
  sufficient.
- The permanent Page Access Token does not expire as long as the WACD_Archiver
  app remains published on Meta's platform. Monitor the archive log periodically
  for authentication errors.
- Warning messages about individual posts (e.g. "Could not fetch comments")
  are normal — some older posts have comments disabled. The archiver logs and
  continues rather than stopping.

---

## Maintenance

- Run the archiver manually until automation is configured.
- If you see authentication errors, the Page Access Token may need to be
  refreshed. Follow Step 2 above and update the `.env` file.
- Consult MRSC guidance (mrsc.org) and your PRA officer for questions about
  records retention schedules and scope of required archiving.
