"""Customized server connection toast and delayed offline indicator."""

from __future__ import annotations

import reflex as rx
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.function import FunctionStringVar
from reflex_base.vars.sequence import LiteralArrayVar
from reflex_base.utils.imports import ImportVar
from reflex_components_core.base.fragment import Fragment
from reflex_components_sonner.toast import ToastProps, toast_ref

from reflex.utils.codespaces import codespaces_auto_redirect


class ServerConnectionToaster(Fragment):
    """Show one dismiss-button-free toast per server disconnect."""

    def add_hooks(self) -> list[str | Var]:
        toast_id = "websocket-error"
        toast_props = ToastProps(
            description="Check if the server is reachable.",
            close_button=False,
            dismissible=False,
            duration=5000,
            id=toast_id,
            class_name="server-connection-toast",
        )
        monitor_status = FunctionStringVar(
            "useEffect",
            _var_data=VarData(
                imports={
                    "react": ("useEffect",),
                    "$/utils/context": [ImportVar(tag="getConnectErrors")],
                }
            ),
        ).call(
            Var(
                _js_expr=f"""
() => {{
    let wasDisconnected = false;
    const syncConnectionStatus = () => {{
        const errors = getConnectErrors();
        const isDisconnected = Array.isArray(errors) && errors.length >= 2;
        document.documentElement.setAttribute(
            "data-gf-server-disconnected",
            isDisconnected ? "true" : "false"
        );
        if (isDisconnected === wasDisconnected) {{
            return;
        }}
        wasDisconnected = isDisconnected;
        if (isDisconnected) {{
            const lastError = errors[errors.length - 1]?.message || "websocket error";
            toast?.error(
                "Cannot connect to server: " + lastError + ".",
                toast_props
            );
        }} else {{
            toast?.dismiss("{toast_id}");
        }}
    }};
    const updateNetworkStatus = () => {{
        document.documentElement.setAttribute(
            "data-gf-network-offline",
            navigator.onLine ? "false" : "true"
        );
    }};
    syncConnectionStatus();
    updateNetworkStatus();
    const connectionPoll = window.setInterval(syncConnectionStatus, 250);
    window.addEventListener("offline", updateNetworkStatus);
    window.addEventListener("online", updateNetworkStatus);
    return () => {{
        window.clearInterval(connectionPoll);
        window.removeEventListener("offline", updateNetworkStatus);
        window.removeEventListener("online", updateNetworkStatus);
    }};
}}
"""
            ),
            LiteralArrayVar.create([]),
        )
        hooks = [
            Var(f"const toast = {toast_ref};"),
            f"const toast_props = {LiteralVar.create(toast_props)!s};",
            monitor_status,
        ]
        return hooks


def server_connection_overlay() -> rx.Component:
    """Replace Reflex's long-lived, dismissible connection toaster."""
    return rx.fragment(
        ServerConnectionToaster.create(),
        rx.icon(
            "server_off",
            class_name="server-off-indicator",
            aria_label="Server disconnected",
            title="Server disconnected",
            size=32,
        ),
        rx.icon(
            "wifi_off",
            class_name="wifi-off-indicator",
            aria_label="Internet connection unavailable",
            title="Internet connection unavailable",
            size=32,
        ),
        *codespaces_auto_redirect(),
    )
