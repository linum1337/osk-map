"use strict";

const q = id => document.getElementById(id);
const make = (tag, cls, value) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (value !== undefined) node.textContent = value;
  return node;
};

const newRecipes = new Set(["berry-galette", "vanilla-cheesecake", "oatmeal-raisin", "chocolate-truffles"]);
const photoIds = new Set(["cookies", "brownie", "muffins", "vanilla-cupcakes", "apple-crumble", "cocoa-sponge", "shortbread", "meringue", "cinnamon-rolls", ...newRecipes]);
const specialPhotoFiles = new Map([
  ["cookies", "cookies-with-chocolate-chips"],
  ["8effbfe0c849782443da2822", "burger-buns"],
]);
const photoPath = recipe => {
  if (recipe.photoHidden) return "";
  if (typeof recipe.photo === "string" && /^[a-f0-9]{64}$/.test(recipe.photo)) return `/baking/photos/uploaded/${recipe.photo}.jpg`;
  const id = recipe.legacyPhoto || recipe.id;
  const file = specialPhotoFiles.get(id) || (photoIds.has(id) ? id : "");
  return file ? `/baking/photos/v1/${file}.webp` : "";
};
const secrets = new Set(["secret-cold-dough", "secret-tray", "secret-ganache"]);
const dialog = q("recipe");
const qty = q("qty");
const format = new Intl.NumberFormat("ru", { maximumFractionDigits: 2 });
const plural = new Intl.PluralRules("ru");
let recipes = [], current, selected = "Все";

function repaint() {
  const categories = ["Все", ...new Set(recipes.map(r => r.cat))];
  const filters = q("filters");
  filters.replaceChildren(...categories.map(cat => {
    const button = make("button", "pill", cat);
    button.type = "button";
    button.setAttribute("aria-pressed", String(cat === selected));
    button.onclick = () => {
      selected = cat;
      repaint();
      [...filters.children].find(n => n.textContent === cat)?.focus();
    };
    return button;
  }));
  const shown = recipes.filter(r => selected === "Все" || r.cat === selected);
  const endings = { one: "рецепт", few: "рецепта", many: "рецептов", other: "рецепта" };
  q("catalog-status").textContent = shown.length ? `${shown.length} ${endings[plural.select(shown.length)]}` : "Рецептов пока нет.";
  q("cards").replaceChildren(...shown.map(card));
}

function card(recipe) {
  const result = make("article", "card");
  const tile = make("div", "tile");
  tile.setAttribute("aria-hidden", "true");
  const photo = photoPath(recipe);
  const fallback = () => {
    tile.classList.add("tile-fallback");
    tile.textContent = "Из тетради";
  };
  if (photo) {
    const img = make("img");
    img.alt = "";
    img.width = 740;
    img.height = 555;
    img.loading = "lazy";
    img.decoding = "async";
    img.onerror = fallback;
    img.src = photo;
    tile.append(img);
  } else fallback();
  const body = make("div", "card-body");
  const meta = make("p", "meta");
  meta.append(make("span", null, recipe.cat), make("span", "duration", recipe.time));
  const title = make("h3");
  const button = make("button", null, recipe.title);
  button.type = "button";
  button.setAttribute("aria-label", `Открыть рецепт: ${recipe.title}`);
  button.onclick = () => openRecipe(recipe);
  title.append(button);
  const read = make("span", "read-link", "Читать рецепт");
  read.setAttribute("aria-hidden", "true");
  body.append(meta, title, make("p", "desc", recipe.desc), read);
  result.append(tile, body);
  return result;
}

function ingredientList() {
  const multiplier = Number(qty.value) / current.qty;
  q("ingredients").replaceChildren(...current.ing.map(([amount, unit, name]) => {
    const item = make("li"), label = make("label"), check = make("input");
    check.type = "checkbox";
    label.append(check, make("span", null, `${format.format(amount * multiplier)} ${unit} ${name}`));
    item.append(label);
    return item;
  }));
}

function openRecipe(recipe) {
  current = recipe;
  q("modal-cat").textContent = recipe.cat;
  q("modal-title").textContent = recipe.title;
  q("modal-time").textContent = recipe.time;
  const image = q("modal-photo"), photo = photoPath(recipe);
  image.hidden = !photo;
  if (photo) image.src = photo;
  else image.removeAttribute("src");
  const amounts = [...new Set([.5, 1, 1.5, 2].map(n => Math.max(1, Math.round(recipe.qty * n))))];
  qty.replaceChildren(...amounts.map(n => {
    const option = make("option", null, `${n} ${recipe.unit === "порций" ? "порц." : "шт."}`);
    option.value = n;
    return option;
  }));
  qty.value = recipe.qty;
  ingredientList();
  q("steps").replaceChildren(...recipe.steps.map(step => make("li", null, step)));
  const tip = q("recipe-tip");
  tip.hidden = !recipe.tip;
  tip.textContent = recipe.tip ? `Совет: ${recipe.tip}` : "";
  dialog.showModal();
  dialog.scrollTop = 0;
}

qty.onchange = ingredientList;
q("modal-photo").onerror = event => { event.currentTarget.hidden = true; };
fetch("/baking/api/catalog").then(async response => {
  if (!response.ok) throw new Error();
  return response.json();
}).then(({ items, settings = {} }) => {
  recipes = items.filter(item => item.kind === "recipe");
  if (!settings.customOrder) recipes.sort((a, b) => Number(newRecipes.has(b.id)) - Number(newRecipes.has(a.id)));
  repaint();
  const brownie = recipes.find(r => r.id === (settings.featuredId || "brownie")) || recipes.find(r => r.id === "brownie");
  const featured = q("featured");
  if (brownie) {
    featured.hidden = false;
    featured.textContent = "Рецепт: " + brownie.title;
    featured.onclick = () => openRecipe(brownie);
  }
  const tips = items.filter(item => item.kind === "tip");
  const isSecret = tip => typeof tip.featuredTip === "boolean" ? tip.featuredTip : secrets.has(tip.id);
  const featuredTips = tips.filter(isSecret);
  q("secrets").hidden = !featuredTips.length;
  q("secrets-nav").hidden = !featuredTips.length;
  q("secret-cards").replaceChildren(...featuredTips.map(tip => {
    const article = make("article", "secret-card");
    article.append(make("h3", null, tip.title), make("p", null, tip.body));
    return article;
  }));
  q("tips").replaceChildren(...tips.filter(tip => !isSecret(tip)).map(tip => {
    const item = make("details");
    item.append(make("summary", null, tip.title), make("p", null, tip.body));
    return item;
  }));
}).catch(() => {
  q("catalog-status").textContent = "Не получилось загрузить рецепты. Обнови страницу.";
});
