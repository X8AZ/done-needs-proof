"""lmfit issue #1072: Model.fit with nan_policy='omit' must accept plain lists, and drop the NaN."""
import math

from lmfit.models import GaussianModel

x = [i * 0.05 - 5 for i in range(201)]
y = [3 * math.exp(-(v - 0.5) ** 2 / (2 * 0.8 ** 2)) for v in x]
y[7] = float("nan")
model = GaussianModel(nan_policy="omit")
fit = model.fit(y, model.make_params(amplitude=5, center=0, sigma=1), x=x)
print("points fitted:", fit.ndata)
print("center:", round(fit.params["center"].value, 4), "sigma:", round(fit.params["sigma"].value, 4))
