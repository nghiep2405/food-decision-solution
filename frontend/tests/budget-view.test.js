import test from 'node:test';
import assert from 'node:assert/strict';
import { createBudgetView } from '../src/features/budget/view.js';

function setup() {
  const field = (role, value = '') => ({
    dataset: { role },
    value,
    innerHTML: '',
    textContent: '',
    setAttribute(name, value) {
      this[name] = value;
    },
  });

  const nodes = {
    diners: field('diners', '2'),
    'budget-value': field('budget-value', '100000'),
    menu: field('menu'),
    summary: field('summary'),
    'form-error': field('form-error'),
  };

  const handlers = {};

  const root = {
    querySelector(selector) {
      return nodes[
        selector.match(/data-role="([^"]+)"/)[1]
      ];
    },

    addEventListener(type, fn) {
      handlers[type] = fn;
    },

    removeEventListener(type) {
      delete handlers[type];
    },

    replaceChildren() {},
  };

  const view = createBudgetView({
    restaurant: { name: 'Test restaurant' },
    initialBudget: 100000,
    menu: [{
      id: 'dish',
      name: 'Test dish',
      verificationStatus: 'verified',

      variants: [
        {
          id: 'small',
          name: 'Small',
          price: 30000
        },
        {
          id: 'large',
          name: 'Large',
          price: 60000
        },
        {
          id: 'unknown',
          name: 'Unknown',
          price: null
        },
      ],
    }],
  });

  view.mount(root);

  return {
    view,
    nodes,

    variant(value) {
      handlers.change({
        target: {
          dataset: {
            role: 'variant',
            itemId: 'dish'
          },
          value
        }
      });
    },

    click(action) {
      handlers.click({
        target: {
          closest: () => ({
            dataset: {
              action,
              itemId: 'dish'
            }
          })
        }
      });
    },

    input(role, value) {
      nodes[role].value = value;
      handlers.input({
        target: nodes[role]
      });
    },

    mode(value) {
      handlers.change({
        target: {
          dataset: {},
          name: 'budgetMode',
          value
        }
      });
    },
  };
}

test('WP4 remembers variant before adding and after quantity reaches zero', () => {
  const h = setup();

  h.variant('large');

  assert.match(
    h.nodes.menu.innerHTML,
    /value="large" selected/
  );

  h.click('plus');

  assert.equal(
    h.view.getSummary().estimatedTotal,
    60000
  );

  h.click('minus');
  h.click('plus');

  assert.equal(
    h.view.getSummary().items[0].variantId,
    'large'
  );

  h.click('reset');
  h.click('plus');

  assert.equal(
    h.view.getSummary().estimatedTotal,
    30000
  );
});

test('WP4 invalid input clears stale summary across other actions', () => {
  const h = setup();

  h.click('plus');
  h.input('budget-value', '');

  assert.equal(
    h.view.getSummary(),
    null
  );

  assert.doesNotMatch(
    h.nodes.summary.innerHTML,
    /budget-summary__row|budget-usage__/
  );

  h.click('plus');
  h.mode('perPerson');
  h.input('diners', '3');

  assert.equal(
    h.view.getSummary(),
    null
  );

  assert.equal(
    h.nodes['budget-value']['aria-invalid'],
    'true'
  );

  h.input('budget-value', '40000');

  assert.equal(
    h.view.getSummary().budget,
    120000
  );

  assert.equal(
    h.view.getSummary().estimatedTotal,
    60000
  );
});

test('WP4 requires both fields valid and accepts zero budget', () => {
  const h = setup();

  h.click('plus');
  h.input('diners', '0');
  h.input('budget-value', '-1');

  assert.equal(
    h.nodes.diners['aria-invalid'],
    'true'
  );

  assert.equal(
    h.nodes['budget-value']['aria-invalid'],
    'true'
  );

  h.input('budget-value', '0');

  assert.equal(
    h.view.getSummary(),
    null
  );

  h.input('diners', '2');

  assert.equal(
    h.view.getSummary().status,
    'exceeded'
  );

  assert.equal(
    h.nodes['form-error'].textContent,
    ''
  );
});

test('WP4 unknown price keeps uncertainty and hides usage percent', () => {
  const h = setup();

  h.variant('unknown');
  h.click('plus');

  assert.equal(
    h.view.getSummary().status,
    'uncertain'
  );

  assert.doesNotMatch(
    h.nodes.summary.innerHTML,
    /budget-usage__/
  );
});
