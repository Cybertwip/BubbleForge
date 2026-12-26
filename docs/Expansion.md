# Plasma input, expansion work and gravity

[Reference view](Expansion.png) · [Capillary scale](ExpansionCapillary.png) · [Pulse sweep](../assets/expansion.json) · [Larger chamber comparison](../research/expansion_targets.json)

**The injected energy and its timing determine how far the seed expands.** The live optimizer accepts a maximum radius of 1.75 times the seed and the live solver has additional full-cycle validity checks. Those checks restrict which cases can receive electrical recovery credit. They do not set a physical maximum radius.

The new [first-expansion solver](../physics/expansion.py) shares the [loaded radial equation](../physics/forced_compression.py), incident waves and gas parameters with the live model. It follows growth from rest until wall velocity crosses zero from above. A wall speed of 0.10 times the speed of sound stops integration. Open points or crosses show the last resolved radius in a stopped run. They supply no evidence for a decrease in peak size. The study ends before collapse and predicts no electrical return.

## Energy accounting

J1 supplies the drivers. The outputs of the wall pickup and receiver shell go to storage or the auxiliary load. This is a powered recovery system. The current wiring does not feed the battery back into the plasma driver.

For a 33 µm seed at 88,477 Pa, the two incident wave drives each cost 1 nJ. Their combined acoustic budget is about 0.1 nJ. The plasma branch supplies a separate energy $E_s$. Assumed confinement of 85% and thermalization of 65% leave $Q=0.5525 E_s$ as heat. The temperature-independent thermal reservoir obeys

$$
\dot E_h=P_{\rm heat}(t)-p_h\dot V-E_h/\tau_h,\qquad p_h=(\gamma_h-1)E_h/V,\qquad V=4\pi R^3/3.
$$

The reference thermal decay time is 18 µs. The two pulse schedules have the same integral at equal source energy.

- The short pulse follows the normalized production Gaussian centered at 0.75 µs, with standard deviation 0.23 µs. The study truncates it eight standard deviations after the center.
- The shaped pulse uses $P_{\rm heat}=140Q x^3(1-x)^3/T$ for $x=t/T$ between 0 and 1. The window is $T=\max(2.59\ \mathrm{µs}, L/s)$ with $L=(3Q/(4\pi\Delta p))^{1/3}$ and $\Delta p=p_\infty-p_v$. The scale $s$ schedules the pulse. The integrator independently solves the wall speed and radius. Six values of $s$ were compared below.

The cavity energy plotted in the simulator is the increase in reversible potential relative to the initial equilibrium. For initial gas pressure $p_{g0}=\Delta p+2\sigma/R_0$,

$$
W(R)=\Delta p(V-V_0)+4\pi\sigma(R^2-R_0^2)
+\frac{p_{g0}V_0}{\gamma-1}\left[(R_0/R)^{3(\gamma-1)}-1\right].
$$

The pressure-volume term grows as $R^3$. Increasing radius therefore requires additional work. The cold gas releases energy as it expands. The model tracks the injected hot reservoir separately. See [Liang and colleagues on the energy partition in laser-induced cavitation](https://doi.org/10.1017/jfm.2022.202) for a detailed treatment of phase change, liquid compression and shock emission in a different physical setting.

| Plasma input per cell | Pulse | First peak radius | Cavity potential increase |
| ---: | --- | ---: | ---: |
| 138 nJ | Short | 57.49 µm | 41.04 nJ |
| 276 nJ | Short | 70.12 µm | 94.64 nJ |
| 10 µJ | Short | 224 µm | 4.06 µJ |
| 1 mJ | Short | 1.004 mm | 0.366 mJ |
| 1 mJ | Shaped | 1.012 mm | 0.375 mJ |
| 12.175 mJ | Shaped | 2.261 mm | 4.177 mJ |
| 21.597 mJ | Shaped | 2.712 mm | 7.206 mJ |

The last two rows extend through the installed 2 mm source position in an unbounded-water calculation. The live far-field assumption already fails at 0.2 mm. At 138 nJ the reversible bound computed by solving $W(R)=Q+E_{\rm waves}$ is 66.4 µm. Cooling, wall work and emission help explain why the solved peak is smaller. At every completed peak the generator checks source work, this bound and the energy residual. A stopped event can have a large residual and is excluded from the peak curve.

## Gravity affects translation, shape and radial motion differently

The study uses a leading-order added-mass model for the translating center in an unbounded liquid with negligible gas mass and no drag. Taking $z$ upward and $w=\dot z$,

$$
\frac{d}{dt}\left(\frac12\rho Vw\right)=\rho g V,\qquad
\dot w=2g-3\dot Rw/R.
$$

The [loaded radial pressure difference](Acoustics.md) gains $\rho g z + \rho w^2/4$ and its corresponding derivative. The energy audit includes translation $\rho Vw^2/4$ and hydrostatic potential $-\rho gVz$. The integrated buoyant impulse is $\rho g\int V\,dt$. The JSON also reports the excess impulse above that of the stationary seed over the same time. This reduction follows the potential-flow translation terms discussed by [Zhang and colleagues](https://doi.org/10.1063/5.0145415). It omits boundary interactions and deformation.

Two dimensionless ratios answer different questions.

- The radius-based [Bond number](https://thales.mit.edu/bush/wp-content/uploads/2025/02/18357-Lec3-slides-2025.pdf#page=10) is $Bo=\rho gR^2/\sigma$. At the Earth capillary length of 2.712 mm, the hydrostatic difference across the diameter and the Laplace pressure are each about 53.1 Pa. Shape changes deserve investigation at this scale.
- The [hydrostatic anisotropy parameter](https://cav2018.jhu.edu/wp-content/uploads/Supponen-Outi.pdf#page=1) is $\zeta=\rho gR/\Delta p$. At the same radius it is only 0.000308. The 86.1 kPa driving pressure is much larger than the hydrostatic variation over one radius. Comparing 1 g with 0 g changes the predicted peak radius by less than 0.0001% in this spherical model. A shape-resolving solver would be required to predict jets, breakup or asymmetric collapse.

## A chamber large enough for the capillary scale

The [inverse calculation](../tools/expansion_study.py) moves the hypothetical source to 30 mm and the shell to 33.033 mm from the seed center. It solves for the input required to reach $Bo=1$ at 1 g. All six runs preserve more than ten peak radii of clearance, and each turning point is checked again with half the maximum time step. The [Expansion 96 KiCad project](Expansion96.md) uses these dimensions. The original 224-cell hardware project remains separate.

| Pulse scale $s$ | Duration | Plasma input | Peak Mach | Drive at 224 cells, 8 Hz |
| ---: | ---: | ---: | ---: | ---: |
| 55 m/s | 69.08 µs | 35.81 mJ | 0.019 | 70.59 W |
| 95 m/s | 37.05 µs | 28.47 mJ | 0.027 | 56.12 W |
| 150 m/s | 22.46 µs | 24.98 mJ | 0.036 | 49.24 W |
| 220 m/s | 14.93 µs | 23.15 mJ | 0.046 | 45.63 W |
| 300 m/s | 10.79 µs | 22.18 mJ | 0.056 | 43.72 W |
| 400 m/s | 8.02 µs | 21.60 mJ | 0.067 | 42.57 W |

The last row uses the least input of these six trials. At 264.1 µs the center has risen 0.364 µm. Of the 11.931 mJ of modeled heat, approximately 7.206 mJ is stored in the cavity, 2.434 mJ goes to cooling, 1.178 mJ to mechanical wall work, 1.086 mJ to radiation and 0.0033 mJ to viscosity. The energy residual is about 0.0244 mJ, or 0.20% of deposited heat. It receives no credit. Signed wave work and the smaller terms are included in the numerical report.

Average drive includes both wave drives and the assumed 10% driver overhead. The full 224-cell drive would exceed the 24 W bus. The [three-bank schedule](../hardware/expansion96/schedule.csv) costs about 18.24 W for the drives alone. Even if all remaining mechanical energy reached storage, the [upper bound](../hardware/expansion96/power.json) is 7.29 W against at least 10.95 W of loss. This estimate excludes controls and main load. Peak delivery, discharge electronics, switching, receiver performance and repetition after collapse are unverified.

**Sensitivity at fixed input and pulse duration** is substantial. Halving confinement reduces the predicted peak from 2.712 mm to 2.166 mm. Halving the cooling time gives 2.596 mm and doubling it gives 2.793 mm. Setting vapor pressure to zero gives 2.690 mm. These are assumptions to test against time-resolved radius and input-energy measurements. The model describes heating of a prepared gas seed. It lacks plasma ignition kinetics, a vapor mass and latent-heat balance, shock resolution and a deformable moving boundary. The large-radius results are theoretical extrapolations.

## Reproduction

Run the following in a source checkout with the Python circuit dependencies installed.

~~~sh
python3 -B tools/expansion_study.py
python3 -B -m unittest discover -s tests -p test_expansion.py -v
cargo run --release --locked -- --expansion study.json
~~~

Each series includes actual injected heat through the recorded endpoint, planned plasma input, the speed and geometry checks, a time-radius trace in SI units and separate energy terms. The native export and web **Study data** link use the same generated file.
