import { expect, test } from "@playwright/test";

const email = process.env.FSAT_E2E_EMAIL ?? "admin@fsat.ma";
const password = process.env.FSAT_E2E_PASSWORD ?? "admin123!";

test("login, generate, open the simulator, move a session and undo", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const shot = (name: string) => page.screenshot({ path: `test-results/shots/${name}.png` });

  await page.goto("/");
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page.getByRole("heading", { name: "Tableau de bord" })).toBeVisible();

  await page.goto("/generate");
  await page.locator('input[name="time"]').fill("30");
  await page.getByRole("button", { name: "Lancer" }).click();
  await expect(page.getByRole("link", { name: "Ouvrir dans le simulateur" })).toBeVisible({ timeout: 90_000 });
  await shot("generate");
  await page.getByRole("link", { name: "Ouvrir dans le simulateur" }).click();

  await expect(page.getByRole("heading", { name: "Simulateur" })).toBeVisible();
  const cards = page.locator("td [role=button]");
  await expect(cards.first()).toBeVisible();
  await cards.first().click();
  await expect(page.getByText(/Violations \(/)).toBeVisible();
  await shot("simulator");

  // Drag the card and check the heatmap appears, then drop it on a free cell.
  const box = (await cards.first().boundingBox())!;
  await page.mouse.move(box.x + 10, box.y + 10);
  await page.mouse.down();
  await page.mouse.move(box.x + 60, box.y + 40, { steps: 5 });
  const free = page.locator('td[title^="Libre"], td[title^="Dégrade"]');
  await expect(free.first()).toBeVisible();
  await shot("heatmap");
  const target = (await free.last().boundingBox())!;
  await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 10 });
  await page.mouse.up();
  const undo = page.getByRole("button", { name: "Annuler", exact: true });
  await expect(undo).toBeEnabled();
  await undo.click();
  await expect(page.getByRole("button", { name: "Rétablir" })).toBeEnabled();

  for (const [path, name] of [
    ["/", "dashboard"],
    ["/data", "data"],
    ["/import", "import"],
    ["/constraints", "constraints"],
    ["/versions", "versions"],
    ["/exports", "exports"],
    ["/settings", "settings"],
  ]) {
    await page.goto(path);
    await expect(page.locator("h1")).toBeVisible();
    await page.waitForLoadState("networkidle");
    await shot(name);
  }
  expect(errors).toEqual([]);
});
