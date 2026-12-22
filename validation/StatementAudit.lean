-- SPDX-License-Identifier: Apache-2.0
import Mathlib.Order.Filter.AtTopBot.Tendsto

/-! Two cases where a well-typed statement needs a closer reading. -/

namespace StatementAudit

-- Check the inferred domain before interpreting ε as a small positive real.
def tiny : Prop := ∃ ε > 0, ε < 1

set_option pp.numericTypes true in
set_option pp.funBinderTypes true in
#print tiny

theorem noTiny : ¬ tiny := by
  rintro ⟨ε, h, k⟩
  exact Nat.not_lt_of_ge h k

open Filter
open scoped Filter

def sizes : Set ℕ := {1, 2}
def two : sizes := ⟨2, Or.inr rfl⟩

theorem largest : IsTop two := by
  rintro ⟨n, hn⟩
  change n ≤ 2
  change n = 1 ∨ n = 2 at hn
  omega

-- No natural number in the set reaches the tail starting at 3.
theorem ambient : (atTop : Filter ℕ) ⊓ 𝓟 sizes = ⊥ := by
  apply empty_mem_iff_bot.mp
  change ∀ᶠ _ in (atTop : Filter ℕ) ⊓ 𝓟 sizes, False
  apply eventually_inf_principal.mpr
  filter_upwards [eventually_ge_atTop (3 : ℕ)] with n hn h
  change n = 1 ∨ n = 2 at h
  omega

-- Within the subtype the final tail consists of the largest element.
theorem onSubtype : (atTop : Filter sizes) = 𝓟 {two} := by
  rw [largest.atTop_eq]
  congr 1
  ext x
  exact ⟨fun h => le_antisymm (largest x) h, fun h => ge_of_eq (show x = two from h)⟩

theorem nontrivialSubtype : (atTop : Filter sizes).NeBot := by
  rw [onSubtype]
  exact ⟨fun h => by
    have he := empty_mem_iff_bot.mpr h
    exact (mem_principal.mp he) (show two ∈ ({two} : Set sizes) from rfl)⟩

theorem noGrowth : ¬ Tendsto (fun n : sizes => n.val) atTop atTop := by
  rw [onSubtype, tendsto_atTop]
  intro h
  have ht := (eventually_principal.mp (h 3)) two rfl
  exact (by decide : ¬ (3 : ℕ) ≤ 2) ht

#print axioms noTiny
#print axioms ambient
#print axioms onSubtype
#print axioms nontrivialSubtype
#print axioms noGrowth

end StatementAudit
