from bot.sources.base import CallbackRoute, EditableField, JobSource


class _FonteFake(JobSource):
    name = "fake"
    tag = "<b>[Fake]</b>"
    editable_fields = (
        EditableField(
            code="v", button="✏️ Editar valor", prompt="Novo valor:", invalid_msg="Valor inválido.",
            parse=lambda raw: raw.strip() or None,
            apply=lambda proposal, valor: proposal.update(valor=valor) or f"Valor: {valor}",
        ),
    )

    def __init__(self):
        self.entregues, self.rejeitadas, self.cliques = [], [], []

    def owns_id(self, project_id):
        return project_id.startswith("fk-")

    def run_cycle(self, config):
        self.queue_for_approval({"id": "fk-1", "title": "Item fake"}, {"valor": "a"})

    def render_approval(self, project, proposal):
        keyboard = {"inline_keyboard": [
            self.edit_buttons(project["id"]),
            [{"text": "✅", "callback_data": f"approve:{project['id']}"}],
        ]}
        return f"{self.tag} {project['title']}: {proposal['valor']}", keyboard

    def deliver(self, entry):
        return True, "entregue"

    def on_delivered(self, entry, success, detail):
        self.entregues.append((entry["project_id"], entry["proposal"]["valor"], success))

    def on_rejected(self, entry):
        self.rejeitadas.append(entry["project_id"])

    def callback_routes(self):
        return {"fk": CallbackRoute(1, lambda cb: self.cliques.append(cb.args))}


