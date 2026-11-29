const currency = new Intl.NumberFormat("vi-VN", {
  style: "currency",
  currency: "VND",
  maximumFractionDigits: 0,
});

document.querySelectorAll("[data-year]").forEach((node) => {
  node.textContent = new Date().getFullYear();
});

const restaurantCards = [...document.querySelectorAll("[data-cuisine]")];
document.querySelectorAll("[data-filter]").forEach((button) => {
  button.addEventListener("click", () => {
    const filter = button.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach((item) => item.classList.remove("active"));
    button.classList.add("active");
    restaurantCards.forEach((card) => {
      card.hidden = filter !== "all" && card.dataset.cuisine !== filter;
    });
  });
});

const menuInputs = [...document.querySelectorAll("[data-menu-price]")];
const menuTotal = document.querySelector("[data-menu-total]");
const menuCount = document.querySelector("[data-menu-count]");

function updateMenu() {
  const selected = menuInputs.filter((input) => input.checked);
  const total = selected.reduce((sum, input) => sum + Number(input.dataset.menuPrice), 0);
  if (menuTotal) menuTotal.textContent = currency.format(total);
  if (menuCount) menuCount.textContent = `${selected.length} món`;
  localStorage.setItem("foodDecisionTotal", String(total));
}

menuInputs.forEach((input) => input.addEventListener("change", updateMenu));
updateMenu();

const budgetForm = document.querySelector("[data-budget-form]");
if (budgetForm) {
  const mealInput = budgetForm.querySelector("[name=meal]");
  const peopleInput = budgetForm.querySelector("[name=people]");
  const extraInput = budgetForm.querySelector("[name=extra]");
  const resultTotal = document.querySelector("[data-budget-total]");
  const resultPerson = document.querySelector("[data-budget-person]");
  const saved = Number(localStorage.getItem("foodDecisionTotal"));
  if (saved > 0) mealInput.value = saved;

  const calculate = () => {
    const meal = Math.max(0, Number(mealInput.value) || 0);
    const people = Math.max(1, Number(peopleInput.value) || 1);
    const extra = Math.max(0, Number(extraInput.value) || 0);
    const total = meal + extra;
    resultTotal.textContent = currency.format(total);
    resultPerson.textContent = currency.format(total / people);
  };

  budgetForm.addEventListener("input", calculate);
  budgetForm.addEventListener("submit", (event) => {
    event.preventDefault();
    calculate();
  });
  calculate();
}

