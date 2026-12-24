CREATE TABLE IF NOT EXISTS "public"."weekly_reports" (
    "id" uuid DEFAULT gen_random_uuid() NOT NULL,
    "user_id" uuid NOT NULL,
    "program_id" uuid,
    "week_start" date NOT NULL,
    "week_end" date NOT NULL,
    "metrics" jsonb NOT NULL,
    "insights" jsonb,
    "source" text NOT NULL,
    "model" text,
    "input_tokens" integer,
    "output_tokens" integer,
    "created_at" timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT "weekly_reports_source_check" CHECK (("source" = ANY (ARRAY['ai'::text, 'template'::text, 'fallback'::text])))
);

ALTER TABLE "public"."weekly_reports" OWNER TO "postgres";

ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_pkey" PRIMARY KEY ("id");
ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_user_id_week_start_key" UNIQUE ("user_id", "week_start");

CREATE INDEX "idx_weekly_reports_user_week_end" ON "public"."weekly_reports" USING btree ("user_id", "week_end" DESC);

ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_user_id_fkey" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE CASCADE;
ALTER TABLE ONLY "public"."weekly_reports"
    ADD CONSTRAINT "weekly_reports_program_id_fkey" FOREIGN KEY ("program_id") REFERENCES "public"."workout_programs"("id") ON DELETE SET NULL;

CREATE POLICY "Users can read their own weekly reports" ON "public"."weekly_reports" FOR SELECT USING (("auth"."uid"() = "user_id"));

ALTER TABLE "public"."weekly_reports" ENABLE ROW LEVEL SECURITY;

GRANT ALL ON TABLE "public"."weekly_reports" TO "anon";
GRANT ALL ON TABLE "public"."weekly_reports" TO "authenticated";
GRANT ALL ON TABLE "public"."weekly_reports" TO "service_role";
