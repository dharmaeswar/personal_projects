// Extension point: how customers extend and customize the toolkit.
// A DevX product is only useful if teams can add their own rules and their
// own prompt templates without forking the core. Extensions are plain
// objects registered at runtime; the core never imports customer code.
import type { Rule } from "./rules.ts";

export interface PromptTemplate {
  name: string;
  /** Template text; {change_summary}, {findings} and {instructions} are replaced. */
  template: string;
}

export class ExtensionRegistry {
  private rules: Rule[] = [];
  private templates = new Map<string, PromptTemplate>();

  /** Add a customer rule. A rule id that already exists replaces the old one. */
  registerRule(rule: Rule): void {
    const i = this.rules.findIndex((r) => r.id === rule.id);
    if (i >= 0) this.rules[i] = rule;
    else this.rules.push(rule);
  }

  registerPromptTemplate(template: PromptTemplate): void {
    this.templates.set(template.name, template);
  }

  getRules(): Rule[] {
    return [...this.rules];
  }

  getPromptTemplate(name: string): PromptTemplate | undefined {
    return this.templates.get(name);
  }

  listPromptTemplates(): string[] {
    return [...this.templates.keys()];
  }
}
