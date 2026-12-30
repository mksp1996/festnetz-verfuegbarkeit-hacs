"""UI setup; data is never embedded in the repository."""
import hashlib
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from .const import DOMAIN, DEFAULT_INTERVAL, MIN_INTERVAL
from .telekom import Address

class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            data = {key: value.strip() if isinstance(value, str) else value for key, value in user_input.items()}
            try:
                addr = Address(**{key: data.get(key, "") for key in
                    ("postcode", "city", "street", "house_number", "house_number_suffix", "district")})
            except ValueError:
                errors["base"] = "invalid_address"
            if data.get("enable_comparison") and (not data.get("apify_token") or not data.get("accept_comparison_cost")):
                errors["base"] = "comparison_consent"
            if not any(data.get(key) for key in ("telekom", "stiegeler", "enable_comparison")):
                errors["base"] = "no_source"
            if not errors:
                identity = "|".join((addr.postcode, addr.city, addr.street, addr.house_number,
                                     addr.house_number_suffix, addr.district)).casefold()
                await self.async_set_unique_id(hashlib.sha256(identity.encode()).hexdigest())
                self._abort_if_unique_id_configured()
                if not data.get("enable_comparison"):
                    data.pop("apify_token", None)
                data.pop("accept_comparison_cost", None)
                return self.async_create_entry(title=data.get("name") or "Festnetz", data=data)
        schema = vol.Schema({
            vol.Required("name", default="Festnetz"): str,
            vol.Required("postcode"): str,
            vol.Required("city"): str,
            vol.Required("street"): str,
            vol.Required("house_number"): str,
            vol.Optional("house_number_suffix", default=""): str,
            vol.Optional("district", default=""): str,
            vol.Required("interval", default=DEFAULT_INTERVAL): vol.All(vol.Coerce(int), vol.Range(min=MIN_INTERVAL, max=168)),
            vol.Required("telekom", default=True): bool,
            vol.Required("stiegeler", default=False): bool,
            vol.Required("enable_comparison", default=False): bool,
            vol.Optional("apify_token"): selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)),
            vol.Required("accept_comparison_cost", default=False): bool,
        })
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input or {}), errors=errors)
