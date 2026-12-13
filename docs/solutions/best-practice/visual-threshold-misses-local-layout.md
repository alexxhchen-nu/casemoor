---
module: web2/e2e/layout-responsive.e2e.ts
tags: [web2, visual, layout, e2e]
problem_type: best-practice
lesson: 整页截图差异的阈值（2%）会漏掉局部版面回归，例如 1024 宽度下章节栏的位置；版面规则必须用几何断言（元素边界框与相对位置）单独守住。
guard: web2/e2e/layout-responsive.e2e.ts
---
# 视觉差异阈值漏掉局部版面回归

`web2/e2e/visual.e2e.ts` 以 2% 像素差为阈值，一块局部区域移位只占整页很小比例，会在阈值内通过。栏位回归在第 5 批以几何断言发现并守住：`web2/e2e/layout-responsive.e2e.ts` 对 1440×900、1280×800 断言三栏同行且外壳锁定视口，对 1024×768 断言章节栏是编辑区上方的横条、审阅栏在其下，并对各宽度断言栏内行的确定性排布。

守卫：`web2/e2e/layout-responsive.e2e.ts`（规则测试）。截图比对不替代这些断言。
