"""UI setup; data is never embedded in the repository."""
import hashlib
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectOptionDict
from .api import CATALOG
from .supplements import TECHNOLOGIES, make_manual_record
from .const import DOMAIN, DEFAULT_INTERVAL, MIN_INTERVAL
from .telekom import Address

class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 2

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ManualResultsFlow()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            data = {key: value.strip() if isinstance(value, str) else value for key, value in user_input.items()}
            try:
                addr = Address(**{key: data.get(key, "") for key in
                    ("postcode", "city", "street", "house_number", "house_number_suffix", "district")})
            except ValueError:
                errors["base"] = "invalid_address"
            if not errors:
                identity = "|".join((addr.postcode, addr.city, addr.street, addr.house_number,
                                     addr.house_number_suffix, addr.district)).casefold()
                await self.async_set_unique_id(hashlib.sha256(identity.encode()).hexdigest())
                self._abort_if_unique_id_configured()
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
        })
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input or {}), errors=errors)


class ManualResultsFlow(config_entries.OptionsFlow):
    """Fill unavailable automatic results without submitting any external request."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            self.provider = user_input["provider"]
            return await self.async_step_manual()
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required("provider"): SelectSelector(SelectSelectorConfig(options=[
                SelectOptionDict(value=key, label=name) for key, (name, _) in CATALOG.items()
            ])),
        }))

    async def async_step_manual(self, user_input=None):
        errors = {}
        options = dict(self.config_entry.options)
        manual = dict(options.get("manual_results", {}))
        previous = manual.get(self.provider, {})
        if user_input is not None:
            try:
                status = user_input["status"]
                if status == "remove":
                    manual.pop(self.provider, None)
                else:
                    manual[self.provider] = make_manual_record(
                        status, user_input.get("technology"), user_input.get("download_mbps"),
                        user_input.get("upload_mbps"), user_input.get("confirmed"))
            except ValueError as exc:
                errors["base"] = str(exc)
            else:
                options["manual_results"] = manual
                return self.async_create_entry(title="", data=options)
        suggested = {"status": previous.get("status", "offered"),
                     "technology": previous.get("technology") or "fixed_line",
                     "download_mbps": str(previous["download_mbps"]) if previous.get("download_mbps") is not None else "",
                     "upload_mbps": str(previous["upload_mbps"]) if previous.get("upload_mbps") is not None else "",
                     "confirmed": False}
        if user_input is not None:
            suggested.update(user_input)
        schema = vol.Schema({
            vol.Required("status", default="offered"): SelectSelector(SelectSelectorConfig(
                options=["offered", "not_available", "remove"], translation_key="manual_status")),
            vol.Required("technology", default="fixed_line"): SelectSelector(SelectSelectorConfig(
                options=list(TECHNOLOGIES), translation_key="manual_technology")),
            vol.Optional("download_mbps", default=""): str,
            vol.Optional("upload_mbps", default=""): str,
            vol.Required("confirmed", default=False): bool,
        })
        return self.async_show_form(step_id="manual", data_schema=self.add_suggested_values_to_schema(schema, suggested),
                                    description_placeholders={"provider": CATALOG[self.provider][0],
                                                              "check_url": CATALOG[self.provider][1]},
                                    errors=errors)
