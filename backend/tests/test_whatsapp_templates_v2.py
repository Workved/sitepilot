"""The v2 WhatsApp templates: the backend registry
(`message_templates.V2_TEMPLATES` / `V2_AUDIENCE_TEMPLATES`) must send exactly
what each template created in Meta (`tools/siteops_templates_v2.py`) expects -
the same number of body variables, the header, the quick-reply buttons and
whether there is an "Open in SiteOps" button. A mismatch makes Meta reject
every send of that template (error 132000)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

from app.config import settings
from app.services import message_templates
from app.services.message_templates import (
    HEADER_VALUE_MAX,
    ITEM_VARIANTS,
    V2_AUDIENCE_TEMPLATES,
    V2_SILENT_EVENTS,
    V2_TEMPLATES,
    render_components,
    resolve_for,
)

_TOOL = Path(__file__).resolve().parents[2] / "tools" / "siteops_templates_v2.py"
_spec = importlib.util.spec_from_file_location("siteops_templates_v2", _TOOL)
meta_templates = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = meta_templates  # dataclasses look their module up here
_spec.loader.exec_module(meta_templates)


def _backend_specs() -> dict[str, list]:
    """Every v2 template spec the backend can send, by Meta template name."""
    specs: dict[str, list] = {}
    for spec in [*V2_TEMPLATES.values(), *(s for o in V2_AUDIENCE_TEMPLATES.values() for s in o.values() if s),
                 *(s for family in ITEM_VARIANTS.values() for s in family.values())]:
        if spec.session_text is None:
            specs.setdefault(spec.meta_template_name, []).append(spec)
    return specs


class V2RegistryMatchesMetaTests(unittest.TestCase):
    def test_every_template_created_in_meta_is_sent_by_the_backend_and_the_reverse(self):
        created = {t.name for t in meta_templates.TEMPLATES}
        self.assertEqual(set(_backend_specs()), created)

    def test_each_template_gets_the_variables_and_buttons_meta_expects(self):
        by_name = {t.name: t for t in meta_templates.TEMPLATES}
        for name, specs in _backend_specs().items():
            template = by_name[name]
            for spec in specs:
                with self.subTest(template=name):
                    self.assertEqual(len(spec.variable_order), len(template.samples))
                    # A PDF header (long material orders) or "Project: {{1}}".
                    self.assertEqual(spec.header_document, template.document_header)
                    if not spec.header_document:
                        self.assertEqual(spec.header_field, "project_name")
                    self.assertEqual(len(spec.quick_reply_payloads), len(template.quick_replies))
                    self.assertEqual(spec.url_button_field is not None, template.link is not None)
                    if template.link:
                        self.assertEqual(spec.url_button_field, "project_code")

    def test_vendor_templates_never_have_the_portal_button(self):
        for name, specs in _backend_specs().items():
            if name.startswith("vendor_") or name in ("task_assigned_vendor", "task_vendor_removed", "project_vendor_removed"):
                for spec in specs:
                    self.assertIsNone(spec.url_button_field, name)


class ResolveForTests(unittest.TestCase):
    def setUp(self):
        self._original = settings.whatsapp_templates_v2

    def tearDown(self):
        settings.whatsapp_templates_v2 = self._original

    def test_v1_templates_are_used_until_v2_is_switched_on(self):
        settings.whatsapp_templates_v2 = False
        self.assertEqual(resolve_for("task.status_changed").meta_template_name, "task_status_update")
        self.assertEqual(resolve_for("task.vendor_assigned", "staff").meta_template_name, "task_vendor_assigned")

    def test_v2_picks_the_version_for_each_audience(self):
        settings.whatsapp_templates_v2 = True
        self.assertEqual(resolve_for("task.status_changed").meta_template_name, "task_status_changed")
        self.assertIsNone(resolve_for("task.vendor_assigned", "staff"))
        self.assertEqual(resolve_for("task.vendor_assigned", "vendor").meta_template_name, "task_assigned_vendor")
        self.assertEqual(resolve_for("task.rescheduled", "vendor").meta_template_name, "vendor_task_dates_changed")
        self.assertEqual(resolve_for("task.rescheduled", "staff").meta_template_name, "task_dates_changed")
        self.assertEqual(
            resolve_for("project_external_approval.reassigned", "previous_assignee").meta_template_name,
            "approval_handed_over",
        )
        self.assertIsNone(resolve_for("project_external_approval.assigned", "staff"))

    def test_v2_silences_merged_and_in_app_only_events(self):
        settings.whatsapp_templates_v2 = True
        for event_type in V2_SILENT_EVENTS:
            self.assertIsNone(resolve_for(event_type), event_type)

    def test_v2_keeps_v1_for_events_it_does_not_redesign(self):
        settings.whatsapp_templates_v2 = True
        self.assertEqual(resolve_for("user.created").meta_template_name, "siteops_welcome_staff")
        self.assertEqual(resolve_for("vendor_reply.accepted").meta_template_name, "session_vendor_reply_accepted")

    def test_gate_confirmations_become_free_text_replies(self):
        settings.whatsapp_templates_v2 = True
        spec = resolve_for("gate_confirmation.session_closed")
        self.assertIsNotNone(spec.session_text)
        self.assertFalse(spec.is_placeholder)


class RenderV2Tests(unittest.TestCase):
    def test_header_carries_the_project_name_and_long_names_are_cut_to_fit(self):
        spec = V2_TEMPLATES["task.status_changed"]
        long_name = "Futurex Office Interiors Phase Two, Tower B, Floors 11 to 14"
        components = render_components(spec, {"project_name": long_name, "project_code": "PRJ-1"})

        header = components[0]
        self.assertEqual(header["type"], "header")
        text = header["parameters"][0]["text"]
        self.assertLessEqual(len(text), HEADER_VALUE_MAX)
        self.assertTrue(text.endswith("…"))
        self.assertEqual(components[-1], {
            "type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": "PRJ-1"}],
        })

    def test_vendor_job_buttons_carry_the_accept_and_decline_commands(self):
        spec = V2_TEMPLATES["task.vendor_assigned"]
        buttons = [c for c in render_components(spec, {"assignment_ref": "1A2B3C4D"}) if c["type"] == "button"]
        self.assertEqual([b["parameters"][0]["payload"] for b in buttons], ["ACCEPT 1A2B3C4D", "DECLINE 1A2B3C4D"])

    def test_registry_module_has_no_tbd_names_in_v2(self):
        for spec in [*V2_TEMPLATES.values(), *(s for o in V2_AUDIENCE_TEMPLATES.values() for s in o.values() if s)]:
            self.assertFalse(message_templates.is_placeholder_template(spec.meta_template_name))


if __name__ == "__main__":
    unittest.main()
