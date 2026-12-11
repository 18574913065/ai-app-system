export interface DemoAccount {
  username: string;
  password: string;
}

export const demoAccounts: Record<string, DemoAccount> = {
  admin: { username: "admin", password: "admin123456" },
  common: { username: "common", password: "common123456" }
};

export const defaultDemoAccount = demoAccounts.admin;

export function getDemoAccount(username: string): DemoAccount {
  return demoAccounts[username] ?? defaultDemoAccount;
}
