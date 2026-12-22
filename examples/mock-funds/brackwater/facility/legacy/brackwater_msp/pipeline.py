"""Named tasks run in order; each result is stored under its name for later tasks to read."""


class Pipeline:
    def __init__(self, name, tasks):
        self.name = name
        self.tasks = tasks

    def __call__(self, ctx):
        self.run(ctx)
        return None  # a nested pipeline writes its own names into the shared context

    def run(self, ctx):
        ctx.setdefault("_tasks", [])
        for name, task in self.tasks:
            result = task(ctx)
            ctx["_tasks"].append(f"{self.name}.{name}")
            if result is not None:
                ctx[name] = result
        return ctx
