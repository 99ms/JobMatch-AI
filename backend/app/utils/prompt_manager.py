from pathlib import Path

PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"


class PromptManager:
    @staticmethod
    def get_instructions(prompt_name: str, version: str) -> str:
        template = PromptManager.get_prompt(prompt_name, version)
        if version == "v1":
            # Retain the v1 templates while moving their data out of the instruction role.
            instructions, separator, _ = template.partition("\nJOB DESCRIPTION")
            if not separator:
                raise ValueError("Legacy AI prompt is missing its data boundary.")
            return instructions.partition("\nINPUT DATA\n")[0].strip().format()
        return template.strip()

    @staticmethod
    def get_prompt(prompt_name: str, version: str = "v1") -> str:
        """
        Loads a raw prompt template from disk by name and version.
        Example: get_prompt("resume_feedback", "v1")
        Returns the unformatted template string.
        """
        file_path = PROMPTS_DIR / f"{prompt_name}_{version}.txt"

        if not file_path.exists():
            raise FileNotFoundError(f"Prompt file not found: {file_path}")

        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()

    @staticmethod
    def render(prompt_name: str, version: str = "v1", **kwargs: object) -> str:
        """
        Loads a prompt template and substitutes the supplied keyword arguments.
        Raises KeyError if a placeholder in the template is not supplied.
        Example: PromptManager.render("resume_feedback", "v1", job_description=..., resume_stats=...)
        """
        template = PromptManager.get_prompt(prompt_name, version)
        return template.format(**kwargs)
