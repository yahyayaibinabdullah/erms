BEGIN;

ALTER TABLE public.physical_request_notices ADD COLUMN batch_key text, ADD COLUMN delivery_notice_id bigint;

-- Keep the original source of each Inbox message. For pending commands,
-- combine only rows with the same transaction and attempt time.
UPDATE public.physical_request_notices n SET
    delivery_notice_id=CASE WHEN n.sent_at IS NOT NULL THEN n.id END,
    batch_key=concat_ws('/',l.request_id,n.user_id,n.kind,
        CASE WHEN n.sent_at IS NOT NULL THEN 'sent/'||n.id
             WHEN n.kind IN ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation')
                 THEN 'alarm/'||extract(epoch FROM n.occurrence)::text
             WHEN n.kind='review_required' THEN 'review'
             ELSE concat_ws('/','legacy',n.xmin,n.actor_id,extract(epoch FROM n.next_attempt)) END)
FROM public.physical_request_lines l WHERE l.id=n.line_id;

ALTER TABLE public.physical_request_notices ALTER COLUMN batch_key SET NOT NULL;

-- Use the same key for all items in one action for one person.
CREATE FUNCTION public.set_physical_notice_batch() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent bigint; operation text; batch text;
BEGIN
    SELECT request_id,action INTO STRICT parent,operation
    FROM public.physical_request_lines WHERE id=NEW.line_id;
    -- Keep the review event. Only the final decision needs a message.
    IF NEW.kind='changed' AND operation='review'
       AND current_setting('app.combined_request_review',true)='on' THEN
        RETURN NULL;
    END IF;
    IF NEW.kind IN ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation') THEN
        batch:='alarm/'||extract(epoch FROM NEW.occurrence)::text;
    ELSIF NEW.kind='review_required' THEN
        batch:='review';
    ELSE
        batch:=concat_ws('/',pg_current_xact_id(),nullif(current_setting('app.correlation_id',true),''),
            NEW.actor_id,CASE WHEN NEW.kind IN ('changed','decision') THEN operation END);
    END IF;
    NEW.batch_key:=concat_ws('/',parent,NEW.user_id,NEW.kind,batch);
    RETURN NEW;
END $$;
CREATE TRIGGER set_physical_notice_batch BEFORE INSERT ON public.physical_request_notices
FOR EACH ROW EXECUTE FUNCTION public.set_physical_notice_batch();

CREATE INDEX physical_notice_batch_pending ON public.physical_request_notices(batch_key,id) WHERE sent_at IS NULL;
CREATE INDEX physical_notice_delivery ON public.physical_request_notices(delivery_notice_id,user_id,kind);

INSERT INTO public.schema_migrations(version) VALUES ('167_physical_notification_batches');

COMMIT;
