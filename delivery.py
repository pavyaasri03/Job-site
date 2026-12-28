"""Verify Resend's signed events before saving receipt state."""
import base64,hmac,json,time,os

def record(db,headers,body):
    secret=os.environ.get("RESEND_WEBHOOK_SECRET","")
    if not secret.startswith("whsec_"):return 503
    stamp=headers.get("svix-timestamp","")
    event=headers.get("svix-id","")
    if not event or not stamp.isdecimal() or abs(int(stamp)-time.time())>300:return 401
    key=base64.b64decode(secret[6:],validate=True)
    if len(key)<16:return 503
    digest=hmac.digest(key,f"{event}.{stamp}.".encode()+body,"sha256")
    expected="v1,"+base64.b64encode(digest).decode()
    if not any(hmac.compare_digest(s,expected) for s in headers.get("svix-signature","").split()):return 401
    data=json.loads(body)
    status=data["type"].removeprefix("email.")
    if status not in {"delivered","failed","bounced","suppressed","complained","delivery_delayed"}:return 200
    with db() as c:
        if not c.execute("select 1 from alert_receipts where receipt=?",(data["data"]["email_id"],)).fetchone():
            # During provider acceptance, request redelivery rather than losing a receipt race.
            return 503 if c.execute("select 1 from alert_batch").fetchone() else 200
        c.execute("""update alert_receipts set status=?,updated=? where receipt=?
            and status not in ('failed','bounced','suppressed','complained')
            and status<>? and not (status='delivered' and ?='delivery_delayed')""",
            (status,int(time.time()),data["data"]["email_id"],status,status))
    return 200
