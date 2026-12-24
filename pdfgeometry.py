"""Small rectangle, point and matrix types: page space, y running down, units of 1/72 inch."""


class Point:
    __slots__ = ('x', 'y')

    def __init__(self, x, y=None):
        if y is None:
            x, y = x
        self.x, self.y = float(x), float(y)

    def __getitem__(self, i):
        return (self.x, self.y)[i]

    def __iter__(self):
        return iter((self.x, self.y))

    def __len__(self):
        return 2

    def __eq__(self, other):
        return tuple(self) == tuple(other)

    def __hash__(self):
        return hash(tuple(self))

    def __repr__(self):
        return f'Point({self.x}, {self.y})'


class Matrix:
    """(a, b, c, d, e, f): x' = a*x + c*y + e, y' = b*x + d*y + f."""

    def __init__(self, a=1, b=None, c=None, d=None, e=0, f=0):
        if c is None:  # Matrix(sx, sy) is a scale
            sx, sy = a, a if b is None else b
            a, b, c, d = sx, 0, 0, sy
        self.a, self.b, self.c, self.d, self.e, self.f = (float(v) for v in (a, b, c, d, e, f))

    def __iter__(self):
        return iter((self.a, self.b, self.c, self.d, self.e, self.f))

    def __getitem__(self, i):
        return tuple(self)[i]

    def point(self, x, y):
        return self.a * x + self.c * y + self.e, self.b * x + self.d * y + self.f

    def vector(self, x, y):
        return self.a * x + self.c * y, self.b * x + self.d * y

    def rect(self, r):
        points = [self.point(x, y) for x in (r[0], r[2]) for y in (r[1], r[3])]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        return Rect(min(xs), min(ys), max(xs), max(ys))


class Rect:
    """A rectangle (x0, y0, x1, y1). It is empty when it has no area; empty ones intersect nothing."""

    __slots__ = ('x0', 'y0', 'x1', 'y1')

    def __init__(self, *args):
        if len(args) == 1:
            item = args[0]
            if type(item) is Rect:  # the two commonest forms, built millions of times
                self.x0, self.y0, self.x1, self.y1 = item.x0, item.y0, item.x1, item.y1
                return
            if type(item) is tuple and len(item) == 4:
                x0, y0, x1, y1 = item
                self.x0, self.y0, self.x1, self.y1 = float(x0), float(y0), float(x1), float(y1)
                return
        values = []
        for item in args:
            if isinstance(item, (int, float)):
                values.append(item)
            else:
                values.extend(item)
        if not values:
            values = (0, 0, 0, 0)
        self.x0, self.y0, self.x1, self.y1 = (float(v) for v in values)

    def __getitem__(self, i):
        return (self.x0, self.y0, self.x1, self.y1)[i]

    def __iter__(self):
        return iter((self.x0, self.y0, self.x1, self.y1))

    def __len__(self):
        return 4

    def __eq__(self, other):
        try:
            return tuple(self) == tuple(other)
        except TypeError:
            return NotImplemented

    def __hash__(self):
        return hash(tuple(self))

    def __repr__(self):
        return f'Rect({self.x0}, {self.y0}, {self.x1}, {self.y1})'

    @property
    def width(self):
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self):
        return max(0.0, self.y1 - self.y0)

    @property
    def is_empty(self):
        return self.x0 >= self.x1 or self.y0 >= self.y1

    @property
    def is_infinite(self):
        return False

    def get_area(self):
        return self.width * self.height

    __abs__ = get_area

    def __pos__(self):
        return Rect(self)

    def __add__(self, other):
        return Rect(*(a + b for a, b in zip(self, other)))

    def __and__(self, other):
        return Rect(max(self.x0, other[0]), max(self.y0, other[1]), min(self.x1, other[2]), min(self.y1, other[3]))

    def __or__(self, other):
        other = Rect(other)
        if other.is_empty:
            return Rect(self)
        if self.is_empty:
            return other
        return Rect(min(self.x0, other.x0), min(self.y0, other.y0), max(self.x1, other.x1), max(self.y1, other.y1))

    def intersects(self, other):
        if type(other) is not Rect:
            other = Rect(other)
        x0, y0, x1, y1, u0, v0, u1, v1 = self.x0, self.y0, self.x1, self.y1, other.x0, other.y0, other.x1, other.y1
        if x0 >= x1 or y0 >= y1 or u0 >= u1 or v0 >= v1:
            return False
        return not (max(x0, u0) >= min(x1, u1) or max(y0, v0) >= min(y1, v1))

    def contains(self, other):
        if len(other) == 2:  # a point: the left and top edges belong to the rectangle, the others do not
            x, y = other
            return self.x0 <= x < self.x1 and self.y0 <= y < self.y1
        x0, y0, x1, y1 = other
        return self.x0 <= x0 <= x1 <= self.x1 and self.y0 <= y0 <= y1 <= self.y1

    def normalize(self):
        self.x0, self.x1 = sorted((self.x0, self.x1))
        self.y0, self.y1 = sorted((self.y0, self.y1))
        return self
