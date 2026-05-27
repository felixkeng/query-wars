import requests
import mysql.connector
import time

DB = dict(database='vedal_chat', user='root', password='', host='localhost', port=3306)

# ─────────────────────────────────────────
# ADD MORE VOD IDs HERE
# Find them at twitch.tv/vedal987/videos
# Click any VOD and copy the number from the URL
# ─────────────────────────────────────────
VODS = [
    '2779925086',
    '2768907416',
    '2752887161',
    '2763372099',
    '2737352894',
    '2760055722',
    '2770344615',
]

GQL_URL = 'https://gql.twitch.tv/gql'
HEADERS = {'Client-ID': 'kimne78kx3ncx6brgo4mv6wki5h1ko'}
HASH    = 'b70a3591ff0f4e0313d126c6a1502d79a1c02baebb288227c582044aa76adf6a'


def fetch_page(vod_id, offset=0):
    payload = [{'operationName': 'VideoCommentsByOffsetOrCursor',
        'variables': {'videoID': vod_id, 'contentOffsetSeconds': offset},
        'extensions': {'persistedQuery': {'version': 1, 'sha256Hash': HASH}}}]

    for attempt in range(3):
        try:
            res = requests.post(GQL_URL, json=payload, headers=HEADERS, timeout=10)
            if res.status_code == 200:
                break
        except Exception:
            print(f"  Connection error, retry {attempt+1}...")
            time.sleep(5)
    else:
        return [], None

    video = res.json()[0]['data'].get('video')
    if not video:
        return [], None
    data = video.get('comments')
    if not data:
        return [], None

    edges    = data.get('edges', [])
    has_next = data.get('pageInfo', {}).get('hasNextPage', False)

    messages    = []
    last_offset = offset

    for edge in edges:
        node      = edge['node']
        commenter = node.get('commenter') or {}
        message   = node.get('message', {})
        badges    = [b.get('setID', '') for b in message.get('userBadges', [])]
        fragments = message.get('fragments', [])
        text      = ''.join(
            f.get('text', '') or f.get('emote', {}).get('emoteID', '')
            for f in fragments
        )
        last_offset = node.get('contentOffsetSeconds', last_offset)

        messages.append({
            'username': commenter.get('login', ''),
            'message':  text,
            'is_sub':   'subscriber' in badges,
            'is_mod':   'moderator'  in badges,
            'offset':   last_offset,
        })

    next_offset = last_offset + 1 if has_next else None
    return messages, next_offset


def download_vod(vod_id):
    db  = mysql.connector.connect(**DB)
    cur = db.cursor()

    # Add vod_id column if needed
    try:
        cur.execute("ALTER TABLE chat_messages ADD COLUMN vod_id VARCHAR(20)")
        db.commit()
    except:
        pass

    print(f"\n[{vod_id}] Downloading...")
    count   = 0
    skipped = 0
    offset  = 0
    seen    = set()

    while True:
        messages, next_offset = fetch_page(vod_id, offset)

        for m in messages:
            if not m['username'] or not m['message']:
                continue
            key = (m['username'], m['message'][:200], m['offset'])
            if key in seen:
                continue
            seen.add(key)

            try:
                cur.execute("""
                    INSERT IGNORE INTO chat_messages
                        (username, message, is_subscriber, is_moderator, channel, vod_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (m['username'], m['message'], m['is_sub'], m['is_mod'], 'vedal987', vod_id))

                if cur.rowcount == 1:
                    count += 1
                else:
                    skipped += 1

            except Exception as e:
                print(f"  Insert error: {e}")
                continue

        if count % 1000 < 58 and count > 0:
            db.commit()
            print(f"  {count} new, {skipped} dupes skipped...")

        if not next_offset:
            break

        offset = next_offset
        time.sleep(0.3)

    db.commit()
    print(f"  Done! {count} new messages, {skipped} duplicates skipped")
    cur.close()
    db.close()
    return count


if __name__ == "__main__":
    total = 0
    for vod_id in VODS:
        total += download_vod(vod_id)
    print(f"\n✅ Total new messages: {total}")