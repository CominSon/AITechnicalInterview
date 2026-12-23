/** Языки Monaco / editor_language, для которых доступен прогон кода. */
export const RUNNABLE_EDITOR_LANGUAGES = new Set(["python", "sql"]);

/** Навыки в админке с пометкой о прогоне. */
export const RUNNABLE_ADMIN_SKILLS = new Set(["Python", "SQL"]);

export function isRunnableEditorLanguage(language: string | undefined | null): boolean {
  return RUNNABLE_EDITOR_LANGUAGES.has((language || "").trim().toLowerCase());
}

export function isRunnableAdminSkill(skill: string | undefined | null): boolean {
  return RUNNABLE_ADMIN_SKILLS.has((skill || "").trim());
}
