import re
import unicodedata

from odoo import Command, _, models
from odoo.exceptions import UserError

# Types by supplier name; anything not listed is "char"
NB_TYPES = {
    "Medida mínima de voltaje": "integer",
    "Medida máxima de voltaje": "integer",
    "Con linterna": "boolean",
    "Tipo de detector": "select",
    "Indicador": "select",
    "Condición del ítem": "select",
}
NB_SKIP = {"Marca"}


class ProductTemplate(models.Model):
    _inherit = "product.template"

    def _nb_find_or_create(self, model, name, extra=None):
        vals = {"name": name, **(extra or {})}
        domain = [(key, "=", value) for key, value in vals.items()]
        return self.env[model].search(domain, limit=1) or self.env[model].create(vals)

    def _nb_attribute(self, label, attr_set, group, model):
        ascii_label = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
        tech_name = ("x_nb_" + re.sub(r"[^a-z0-9]+", "_", ascii_label.lower()).strip("_"))[:63]
        attr_type = NB_TYPES.get(label, "char")

        attribute = self.env["attribute.attribute"].search(
            [("model_id", "=", model.id), ("name", "=", tech_name)], limit=1
        )
        if not attribute:
            attribute = self.env["attribute.attribute"].create({
                "name": tech_name,
                "field_description": label,
                "model_id": model.id,
                "nature": "custom",
                "attribute_type": attr_type,
                "serialized": True,
                "attribute_group_id": group.id,
                "attribute_set_ids": [Command.link(attr_set.id)],
            })
        elif attr_set not in attribute.attribute_set_ids:
            attribute.attribute_set_ids = [Command.link(attr_set.id)]
        return attribute

    def _nb_value(self, attribute, raw):
        kind = attribute.attribute_type
        if kind == "integer":
            match = re.fullmatch(r"(\d+)\s*V?", raw, re.IGNORECASE)
            if match:
                return int(match.group(1))
        elif kind == "boolean":
            if raw.lower() in ("si", "sí", "no"):
                return raw.lower() != "no"
        elif kind == "select":
            return self._nb_find_or_create(
                "attribute.option", raw, {"attribute_id": attribute.id}
            ).id
        elif kind == "char":
            return raw
        raise UserError(_("Invalid value for %(label)s: %(raw)s",
                          label=attribute.field_description, raw=raw))

    def nb_sync_attributes(self, data):
        self.ensure_one()
        model = self.env["ir.model"]._get("product.template")
        scope = {"model_id": model.id}

        # Keep the product's current set; otherwise use one per supplier category
        attr_set = self.attribute_set_id or self._nb_find_or_create(
            "attribute.set", data["category"], scope
        )
        group = self._nb_find_or_create("attribute.group", "NB", scope)
        self.attribute_set_id = attr_set

        values = {}
        for item in data.get("attributes", []):
            label, raw = item["name"].strip(), item["value"].strip()
            if not raw or label in NB_SKIP:
                continue
            attribute = self._nb_attribute(label, attr_set, group, model)
            values[attribute.name] = self._nb_value(attribute, raw)

        if values:
            self.write(values)
        return True
