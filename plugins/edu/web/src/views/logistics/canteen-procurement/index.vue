<template>
  <ReListPresentation :filters="activeTab === 'plans' ? assistantFilters : {}">
  <main class="canteen-page list-page list-presentation-container">
    <div v-if="planningProgress" class="planning-progress" role="status" aria-live="polite">
      <strong>{{ planningProgress.message }}</strong>
      <el-progress :percentage="planningProgress.progress" />
      <span>可关闭当前窗口，计算将继续进行</span>
    </div>
    <ReMenuViews v-model="activeTab" class="list-tabs" @tab-change="onTabChange">
      <el-tab-pane label="采购计划" name="plans">
        <ReListHeading data-list-key="procurement-plans-v2">
          <template #title>采购计划</template>
        </ReListHeading>
        <section class="list-query-panel">
          <div class="toolbar list-filters">
            <div class="filters">
              <el-input
                v-model="planQuery.keyword"
                clearable
                placeholder="请输入计划编号或名称"
                style="width: 240px"
                @keyup.enter="loadPlans"
              />
              <el-select
                v-model="planQuery.status_code"
                clearable
                placeholder="请选择计划状态"
                style="width: 150px"
                @change="loadPlans"
              >
                <el-option
                  v-for="item in statusOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
              <el-date-picker v-model="purchaseDateFilter" type="date" value-format="YYYY-MM-DD" placeholder="供餐日期" style="width: 170px" @change="planQuery.page = 1; loadPlans()" />
              <span class="list-query-actions"><el-button data-list-query="search" @click="loadPlans"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="Object.assign(planQuery, { keyword: '', status_code: '', page: 1 }); purchaseDateFilter = ''; loadPlans()">重置</el-button></span>
            </div>
          </div>

          <ReListTable
            :list-heading="false"
            list-key="procurement-plans-v2"
            :list-refresh="loadPlans"
            v-loading="planLoading"
            :data="plans"
            stripe
          >
            <el-table-column prop="plan_name" label="计划信息" min-width="240" fixed="left">
              <template #default="{ row }"><ReListIdentity :primary="row.plan_name" :secondary="row.plan_no" /></template>
            </el-table-column>
            <el-table-column prop="plan_no" label="计划编号" width="190" :list-hidden="true" />
            <el-table-column prop="start_date" label="计划周期" width="210">
              <template #default="{ row }">
                {{ row.start_date }} 至 {{ row.end_date }}
              </template>
            </el-table-column>
            <el-table-column prop="student_count" label="就餐规模" width="155">
              <template #default="{ row }">
                学生 {{ row.student_count }} / 教职工 {{ row.staff_count }}
              </template>
            </el-table-column>
            <el-table-column prop="budget_amount" label="预算金额（元）" width="150" align="right">
              <template #default="{ row }">
                {{ formatMoney(row.budget_amount) }}
              </template>
            </el-table-column>
            <el-table-column prop="estimated_amount" label="预计金额（元）" width="150" align="right">
              <template #default="{ row }">{{ formatMoney(row.estimated_amount) }}</template>
            </el-table-column>
            <el-table-column
              prop="nutrition_passed"
              label="营养校验"
              width="110"
              align="center"
            >
              <template #default="{ row }">
                <el-tag :type="row.nutrition_passed ? 'success' : 'warning'">
                  {{ row.nutrition_passed ? "达标" : "需调整" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column
              prop="status_code"
              label="计划状态"
              width="105"
              align="center"
            >
              <template #default="{ row }">
                <el-tag :type="statusType(row.status_code)">
                  {{ statusLabel(row.status_code) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column
              prop="procurement_execution_status_code"
              label="采购状态"
              width="120"
              align="center"
            >
              <template #default="{ row }">
                <el-tag
                  :type="
                    procurementStatusType(row.procurement_execution_status_code)
                  "
                >
                  {{
                    procurementStatusLabel(row.procurement_execution_status_code)
                  }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="260" fixed="right">
              <template #default="{ row }">
                <el-button data-action="view" link type="primary" @click="openPlan(row.id)"
                  >查看</el-button
                >
                <el-button link type="primary" @click="openPlan(row.id, 'daily')"
                  >每日采购</el-button
                >
                <el-button
                  data-action="success"
                  v-if="
                    row.status_code === 'draft' &&
                    hasPerms('canteen_plan:confirm')
                  "
                  link
                  type="success"
                  @click="setPlanStatus(row, 'confirmed')"
                  >确认</el-button
                >
                <el-button
                  data-action="warning"
                  v-if="
                    row.status_code === 'confirmed' &&
                    hasPerms('canteen_plan:confirm')
                  "
                  link
                  @click="setPlanStatus(row, 'draft')"
                  >撤回</el-button
                >
                <el-button
                  data-action="warning"
                  v-if="
                    row.status_code === 'purchasing' &&
                    hasPerms('canteen_plan:cancel')
                  "
                  link
                  type="warning"
                  @click="cancelExecutingPlan(row)"
                  >取消</el-button
                >
                <el-button
                  data-list-action="delete"
                  v-if="
                    row.status_code === 'draft' && hasPerms('canteen_plan:delete')
                  "
                  link
                  type="danger"
                  @click="removePlan(row)"
                  >删除</el-button
                >
              </template>
            </el-table-column>

            <template #list-actions
              ><ActionButton
                intent="create"
                v-if="hasPerms('canteen_plan:create')"
                @click="openGenerate"
                >生成周期菜谱</ActionButton
              ></template
            >

            <template #list-pagination
              ><div class="pager">
                <ReListPagination
                  v-model:current-page="planQuery.page"
                  v-model:page-size="planQuery.page_size"
                  :total="planTotal"
                  @current-change="loadPlans"
                /></div
            ></template>
          </ReListTable>
        </section>
      </el-tab-pane>

      <el-tab-pane label="菜谱与配方" name="recipes">
        <ReListHeading data-list-key="index-1">
          <template #title>菜谱与配方</template>
        </ReListHeading>
        <section class="list-query-panel">
          <div class="toolbar list-filters">
            <div class="filters">
              <el-input
                v-model="recipeQuery.keyword"
                clearable
                placeholder="请输入菜品"
                style="width: 220px"
                @keyup.enter="searchList"
              />
              <el-select
                v-model="recipeQuery.slot_type"
                clearable
                placeholder="请选择菜品类别"
                style="width: 150px"
                @change="loadRecipes"
              >
                <el-option
                  v-for="item in slotOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
              <el-select
                v-model="recipeQuery.confirmed"
                clearable
                placeholder="请选择配方状态"
                style="width: 150px"
                @change="loadRecipes"
              >
                <el-option label="已确认" :value="true" />
                <el-option label="待校准" :value="false" />
              </el-select>
              <div class="list-query-actions">
                <el-button data-list-query="search" type="primary" @click="searchList"
                  >查询</el-button
                >
                <el-button data-list-query="reset" @click="resetList">重置</el-button>
              </div>
            </div>
          </div>
          <el-alert
            title="图片参考菜谱已初始化为待校准配方；核对每人净用量后确认，才会进入自动配餐候选池。"
            type="warning"
            show-icon
            :closable="false"
            class="section-alert"
          />
          <ReListTable
            :list-heading="false"
            list-key="index-1"
            :list-refresh="loadRecipes"
            v-loading="recipeLoading"
            :data="recipes"
            row-key="id"
            stripe
            @selection-change="handleRecipeSelectionChange"
          >
            <el-table-column
              type="selection"
              width="48"
              :selectable="recipeRowSelectable"
            />
            <el-table-column prop="recipe_name" label="菜品" min-width="160" />
            <el-table-column prop="meal_type" label="餐次/类别" width="180">
              <template #default="{ row }">
                {{ mealLabel(row.meal_type) }} · {{ slotLabel(row.slot_type) }}
              </template>
            </el-table-column>
            <el-table-column prop="ingredients" label="参考配方" min-width="330">
              <template #default="{ row }">
                <el-tag
                  v-for="line in row.ingredients.slice(0, 5)"
                  :key="line.item_id"
                  class="formula-tag"
                  effect="plain"
                  >{{ line.item_name }}
                  {{ formatNumber(line.net_quantity_g) }}g/人</el-tag
                >
                <span v-if="row.ingredients.length > 5" class="muted">
                  +{{ row.ingredients.length - 5 }}项
                </span>
              </template>
            </el-table-column>
            <el-table-column
              prop="is_formula_confirmed"
              label="配方状态"
              width="110"
              align="center"
            >
              <template #default="{ row }">
                <el-tag :type="row.is_formula_confirmed ? 'success' : 'warning'">
                  {{ row.is_formula_confirmed ? "已确认" : "待校准" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column
              prop="nutrition_per_serving"
              label="每份能量"
              width="105"
              align="right"
            >
              <template #default="{ row }">
                {{ formatNumber(row.nutrition_per_serving.energy_kcal) }} kcal
              </template>
            </el-table-column>
            <el-table-column label="操作" width="190" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  v-if="hasPerms('canteen_recipe:update')"
                  link
                  type="primary"
                  @click="openRecipe(row)"
                  >编辑/校准</el-button
                >
                <el-button
                  data-list-action="delete"
                  v-if="hasPerms('canteen_recipe:delete')"
                  link
                  type="danger"
                  @click="removeRecipe(row)"
                  >删除</el-button
                >
              </template>
            </el-table-column>

            <template #list-actions
              ><div class="toolbar-actions">
                <ArchiveTransfer
                  kind="recipe"
                  :filters="recipeQuery"
                  @imported="refreshArchives"
                />
                <el-button
                  data-action="success"
                  v-if="hasPerms('canteen_recipe:update')"
                  type="success"
                  :disabled="!selectedRecipes.length"
                  :loading="batchConfirmingRecipes"
                  @click="confirmSelectedRecipes"
                  >批量确认配方</el-button
                >
                <el-button
                  data-list-action="create"
                  v-if="hasPerms('canteen_recipe:create')"
                  type="primary"
                  @click="openRecipe()"
                  >新增菜谱</el-button
                >
              </div></template
            >

            <template #list-pagination
              ><div class="pager">
                <ReListPagination
                  v-model:current-page="recipeQuery.page"
                  v-model:page-size="recipeQuery.page_size"
                  :total="recipeTotal"
                  @current-change="loadRecipes"
                /></div
            ></template>
          </ReListTable>
        </section>
      </el-tab-pane>

      <el-tab-pane label="食材营养档案" name="ingredients">
        <ReListHeading data-list-key="index-2">
          <template #title>食材营养档案</template>
        </ReListHeading>
        <section class="list-query-panel">
          <div class="toolbar list-filters">
            <div class="filters">
              <el-input
                v-model="ingredientQuery.keyword"
                clearable
                placeholder="请输入食材或物料编号"
                style="width: 250px"
                @keyup.enter="searchList1"
              />
              <div class="list-query-actions">
                <el-button data-list-query="search" type="primary" @click="searchList1"
                  >查询</el-button
                >
                <el-button data-list-query="reset" @click="resetList1">重置</el-button>
              </div>
            </div>
          </div>
          <ReListTable
            :list-heading="false"
            list-key="index-2"
            :list-refresh="loadIngredients"
            v-loading="ingredientLoading"
            :data="ingredients"
            stripe
          >
            <el-table-column prop="item_no" label="物料编号" width="120" />
            <el-table-column prop="item_name" label="食材" min-width="130" />
            <el-table-column prop="food_category" label="分类" width="100" />
            <el-table-column prop="edible_rate" label="可食率/损耗率" width="150">
              <template #default="{ row }">
                {{ percent(row.edible_rate) }} / {{ percent(row.loss_rate) }}
              </template>
            </el-table-column>
            <el-table-column
              prop="manual_purchase_price"
              label="参考采购价"
              width="125"
              align="right"
            >
              <template #default="{ row }">
                {{
                  row.manual_purchase_price == null ||
                  toNumber(row.stock_unit_to_kg) <= 0
                    ? "—"
                    : formatMoney(
                        toNumber(row.manual_purchase_price) /
                          toNumber(row.stock_unit_to_kg),
                      )
                }}/kg
              </template>
            </el-table-column>
            <el-table-column
              prop="energy_kcal"
              label="能量"
              width="105"
              align="right"
            >
              <template #default="{ row }"
                >{{ formatNumber(row.energy_kcal) }} kcal</template
              >
            </el-table-column>
            <el-table-column
              prop="protein_g"
              label="蛋白质"
              width="100"
              align="right"
            >
              <template #default="{ row }"
                >{{ formatNumber(row.protein_g) }} g</template
              >
            </el-table-column>
            <el-table-column
              prop="calcium_mg"
              label="钙/铁"
              width="125"
              align="right"
            >
              <template #default="{ row }">
                {{ formatNumber(row.calcium_mg) }}/{{ formatNumber(row.iron_mg) }}
                mg
              </template>
            </el-table-column>
            <el-table-column
              prop="is_nutrition_complete"
              label="营养数据"
              width="105"
              align="center"
            >
              <template #default="{ row }">
                <el-tag :type="row.is_nutrition_complete ? 'success' : 'danger'">
                  {{ row.is_nutrition_complete ? "完整" : "缺失" }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="120" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-action="edit"
                  v-if="hasPerms('canteen_ingredient:update')"
                  link
                  type="primary"
                  @click="openIngredient(row)"
                  >维护</el-button
                >
                <el-button
                  v-if="hasPerms('canteen_ingredient:delete')"
                  data-action="delete"
                  link
                  type="danger"
                  :disabled="Boolean(removingIngredientId)"
                  :loading="removingIngredientId === row.id"
                  @click="removeIngredient(row)"
                  >删除</el-button
                >
              </template>
            </el-table-column>

            <template #list-actions
              ><div class="toolbar-actions">
                <el-button
                  v-if="hasPerms('canteen_ingredient:create')"
                  @click="openIngredientAnalysis"
                >AI 建档任务</el-button>
                <el-button
                  data-list-action="create"
                  v-if="hasPerms('canteen_ingredient:create')"
                  type="primary"
                  @click="openIngredient()"
                  >新增食材档案</el-button
                >
              </div></template
            >

            <template #list-pagination
              ><div class="pager">
                <ReListPagination
                  v-model:current-page="ingredientQuery.page"
                  v-model:page-size="ingredientQuery.page_size"
                  :total="ingredientTotal"
                  @current-change="loadIngredients"
                /></div
            ></template>
          </ReListTable>
        </section>
      </el-tab-pane>
    </ReMenuViews>

    <el-dialog
      v-model="generateVisible"
      title="生成周期菜谱"
      width="780px"
      destroy-on-close
    >
      <el-form
        ref="generateFormRef"
        :model="generateForm"
        :rules="generateRules"
        label-width="120px"
      >
        <el-alert
          title="系统先校验每日营养，再核算预算和每日采购量；只有营养达标且预算可行的周期菜谱才会生成。"
          type="info" :closable="false" show-icon class="section-alert"
        />
        <el-form-item label="计划名称" prop="plan_name">
          <el-input
            v-model="generateForm.plan_name"
            placeholder="例如：第2周菜谱"
          />
        </el-form-item>
        <el-form-item label="计划日期" prop="dateRange">
          <el-date-picker
            v-model="generateForm.dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
          <el-checkbox
            v-model="generateForm.include_weekends"
            class="weekend-check"
            >包含周末</el-checkbox
          >
        </el-form-item>
        <el-form-item label="周期总预算" prop="budget_amount">
          <el-input-number
            v-model="generateForm.budget_amount"
            :min="1"
            :precision="2"
            :step="1000"
          />
          <span class="unit-tip">元；营养达标和预算均满足后才生成</span>
        </el-form-item>
        <el-form-item label="学生人数">
          <div class="count-grid">
            <el-input-number
              v-model="generateForm.default_student_male_count"
              :min="0"
            />
            <span>男生</span>
            <el-input-number
              v-model="generateForm.default_student_female_count"
              :min="0"
            />
            <span>女生</span>
          </div>
        </el-form-item>
        <el-form-item label="教职工人数">
          <el-input-number
            v-model="generateForm.default_staff_count"
            :min="0"
          />
        </el-form-item>
        <el-form-item label="分餐次人数">
          <div class="headcount-editor">
            <div class="headcount-actions">
              <span>默认所有日期、三餐使用上述人数，也可展开逐餐调整。</span>
              <el-button data-action="neutral" plain @click="buildHeadcounts"
                >展开/重置明细</el-button
              >
            </div>
            <ReListTable
              list-key="index-3"
              :list-controls="false"
              v-if="generateForm.headcounts.length"
              :data="generateForm.headcounts"
              size="small"
              border
              max-height="260"
            >
              <el-table-column prop="date" label="日期" width="110" />
              <el-table-column prop="meal_type" label="餐次" width="75">
                <template #default="{ row }">{{
                  mealLabel(row.meal_type)
                }}</template>
              </el-table-column>
              <el-table-column label="男生" width="125">
                <template #default="{ row }"
                  ><el-input-number
                    v-model="row.student_male_count"
                    :min="0"
                    size="small"
                /></template>
              </el-table-column>
              <el-table-column label="女生" width="125">
                <template #default="{ row }"
                  ><el-input-number
                    v-model="row.student_female_count"
                    :min="0"
                    size="small"
                /></template>
              </el-table-column>
              <el-table-column label="教职工" width="125">
                <template #default="{ row }"
                  ><el-input-number
                    v-model="row.staff_count"
                    :min="0"
                    size="small"
                /></template>
              </el-table-column>
            </ReListTable>
          </div>
        </el-form-item>
        <el-form-item label="配餐选择比例">
          <div class="ratio-editor">
            <div class="ratio-editor__header">
              <span>按每道菜预计覆盖人数配置，直接影响预计份数和采购量。</span>
              <el-button data-action="warning" link type="primary" @click="resetAutoMenuRules"
                >恢复默认</el-button
              >
            </div>
            <ReListTable
              list-key="index-4"
              :list-controls="false"
              :data="generateForm.auto_menu_rules"
              size="small"
              border
              max-height="300"
            >
              <el-table-column prop="meal_type" label="餐次" width="75">
                <template #default="{ row }">{{
                  mealLabel(row.meal_type)
                }}</template>
              </el-table-column>
              <el-table-column prop="slot_label" label="类别" width="90" />
              <el-table-column prop="dish_count" label="菜品数" width="75" />
              <el-table-column label="每道选择比例" width="190">
                <template #default="{ row }">
                  <el-input-number
                    v-model="row.selection_percent"
                    :min="1"
                    :max="100"
                    :step="5"
                    :precision="0"
                    size="small"
                  />
                  <span class="ratio-unit">%</span>
                </template>
              </el-table-column>
              <el-table-column label="类别合计" min-width="120">
                <template #default="{ row }">
                  {{ ratioTotalLabel(row) }}
                </template>
              </el-table-column>
            </ReListTable>
          </div>
        </el-form-item>
        <el-form-item label="食堂仓库" prop="warehouse_id">
          <el-select
            v-model="generateForm.warehouse_id"
            filterable
            style="width: 100%"
            placeholder="选择食堂仓库"
          >
            <el-option
              v-for="item in options.warehouses"
              :key="item.warehouse_id"
              :label="item.label"
              :value="item.warehouse_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="菜谱来源">
          <div class="import-box">
            <div>
              <strong>{{
                importedMenuRows.length
                  ? `已导入 ${importedMenuRows.length} 行菜谱`
                  : "系统自动生成"
              }}</strong>
              <p>不导入时按大荤2选1、二荤4选1、小菜2选1和营养汤自动组合。</p>
            </div>
            <div class="import-actions">
              <el-button
                data-list-action="export"
                v-if="hasPerms('canteen_plan:import')"
                @click="downloadTemplate"
                >下载模板</el-button
              >
              <el-upload
                v-if="hasPerms('canteen_plan:import')"
                :auto-upload="false"
                :show-file-list="false"
                accept=".xlsx"
                :on-change="handleMenuFile"
              >
                <el-button data-list-action="import" type="primary" plain
                  >导入菜谱</el-button
                >
              </el-upload>
              <el-button
                data-action="warning"
                v-if="importedMenuRows.length"
                link
                type="danger"
                @click="importedMenuRows = []"
                >清除</el-button
              >
            </div>
          </div>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="generateForm.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <el-alert v-if="generationError" :title="generationError" type="error" :closable="false" show-icon />
      <div v-if="generating && planningProgress" role="status" aria-live="polite">
        <p>{{ planningProgress.message }}</p>
        <el-progress :percentage="planningProgress.progress" />
        <p>可以收起窗口，稍后回来查看计算结果。</p>
      </div>
      <template #footer>
        <el-button data-action="neutral" @click="generateVisible = false">{{ generating ? "收起，后台运行" : "取消" }}</el-button>
        <el-button data-action="primary" type="primary" :loading="generating" :disabled="!!planningProgress && !generating" @click="submitGenerate"
          >生成周期菜谱</el-button
        >
      </template>
    </el-dialog>

    <el-dialog
      v-model="recipeVisible"
      :title="recipeForm.id ? '编辑/校准菜谱' : '新增菜谱'"
      width="900px"
      destroy-on-close
    >
      <el-form :model="recipeForm" label-width="100px">
        <div class="form-grid three">
          <el-form-item label="菜品名称" required>
            <el-input v-model="recipeForm.recipe_name" />
          </el-form-item>
          <el-form-item label="适用餐次" required>
            <el-select v-model="recipeForm.meal_type">
              <el-option label="早餐" value="breakfast" />
              <el-option label="午晚餐" value="lunch_dinner" />
              <el-option label="全部餐次" value="all" />
            </el-select>
          </el-form-item>
          <el-form-item label="菜品类别" required>
            <el-select v-model="recipeForm.slot_type">
              <el-option
                v-for="item in slotOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="每人配方">
          <div class="formula-editor">
            <div
              v-for="(line, index) in recipeForm.ingredients"
              :key="index"
              class="formula-line"
            >
              <el-select
                v-model="line.item_id"
                filterable
                placeholder="选择食材"
                style="flex: 1"
              >
                <el-option
                  v-for="item in options.ingredients"
                  :key="item.item_id"
                  :label="`${item.item_name}（${item.food_category}）`"
                  :value="item.item_id"
                  :disabled="
                    !item.is_active ||
                    !item.nutrition_complete ||
                    isRecipeItemSelected(item.item_id, Number(index))
                  "
                />
              </el-select>
              <el-input-number
                v-model="line.net_quantity_g"
                :min="0.1"
                :precision="1"
              />
              <span>克/人</span>
              <el-checkbox v-model="line.is_seasoning">调料</el-checkbox>
              <el-button
                data-list-action="delete"
                link
                type="danger"
                @click="recipeForm.ingredients.splice(index, 1)"
                >移除</el-button
              >
            </div>
            <el-button
              data-list-action="create"
              plain
              @click="addRecipeIngredient"
              >添加食材</el-button
            >
          </div>
        </el-form-item>
        <el-form-item label="配方状态">
          <el-switch
            v-model="recipeForm.is_formula_confirmed"
            active-text="已核对，允许自动配餐"
            inactive-text="待校准"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="recipeForm.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="recipeVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="savingRecipe" @click="submitRecipe"
          >保存</el-button
        >
      </template>
    </el-dialog>

    <el-dialog
      v-model="ingredientAnalysisVisible"
      title="AI 食材建档任务"
      width="min(820px, calc(100vw - 32px))"
      class="ingredient-analysis-dialog"
      align-center
      destroy-on-close
    >
      <el-table
        v-loading="ingredientAnalysisLoading"
        :data="ingredientAnalysisJobs"
        height="100%"
        row-key="item_id"
        empty-text="暂无待处理的食材"
      >
        <el-table-column prop="item_name" label="物料" min-width="150" />
        <el-table-column prop="item_no" label="物料编号" width="125" />
        <el-table-column label="状态" width="112">
          <template #default="{ row }">
            <div class="ingredient-analysis-status" role="status">
              <span v-if="row.status_code === 'processing'" class="ingredient-analysis-spinner" aria-hidden="true" />
              <span>{{ ingredientJobStatus(row as IngredientAnalysisEntry) }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="进度与结果" min-width="210">
          <template #default="{ row }">
            <div>{{ ingredientJobProgress(row as IngredientAnalysisEntry) }}</div>
            <small v-if="row.status_code === 'review' && ingredientJobMissing(row.result)" class="ingredient-analysis-note">
              {{ ingredientJobMissing(row.result) }}
            </small>
            <small v-if="(row.status_code === 'review' || row.retry_at || row.status_code === 'failed') && ingredientJobNote(row as IngredientAnalysisEntry)"
              class="ingredient-analysis-note" :title="ingredientJobNote(row as IngredientAnalysisEntry)"
            >
              {{ ingredientJobNote(row as IngredientAnalysisEntry) }}
            </small>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="104" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.status_code === 'not_started'" link type="primary"
              @click="openIngredientForAnalysis(row as IngredientAnalysisEntry)">去建档</el-button>
            <el-button v-else-if="isWaitingIngredientRetry(row as IngredientAnalysisEntry)" link type="primary"
              @click="openIngredientForAnalysis(row as IngredientAnalysisEntry)">去重试</el-button>
            <el-button v-else-if="row.status_code === 'review' || row.status_code === 'failed'" link type="primary"
              @click="openIngredientForAnalysis(row as IngredientAnalysisEntry)">去复核</el-button>
            <el-button v-else-if="row.status_code === 'done'" link type="primary" @click="viewAnalyzedIngredient(row as IngredientAnalysisJob)">
              查看档案
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <ListPagination
        v-model:current-page="ingredientAnalysisQuery.page"
        v-model:page-size="ingredientAnalysisQuery.page_size"
        :total="ingredientAnalysisTotal"
        :disabled="ingredientAnalysisLoading"
        @change="loadIngredientAnalysis"
      />
      <template #footer>
        <div class="ingredient-analysis-footer">
          <small v-if="ingredientAnalysisPollError" role="status">状态更新暂时失败，稍后自动重试</small>
          <small v-else-if="hasActiveIngredientJobs">进行中的任务会自动更新</small>
          <el-button :loading="ingredientAnalysisLoading" @click="loadIngredientAnalysis">刷新</el-button>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="ingredientVisible"
      title="维护食材营养与采购参数"
      width="920px"
      class="ingredient-dialog"
      align-center
      destroy-on-close
      @close="ingredientCandidateDetailsOpen = null"
    >
      <el-form
        :model="ingredientForm"
        label-position="top"
        class="ingredient-form"
      >
        <div class="ingredient-material">
          <div v-if="ingredientForm.id || ingredientMaterialLocked || ingredientAnalysisReview" class="ingredient-identity">
            <span>关联物料</span>
            <strong>{{ ingredientForm.item_name }}</strong>
            <small v-if="ingredientForm.item_no">{{ ingredientForm.item_no }}</small>
          </div>
          <el-form-item v-else label="关联物料" required>
            <el-select
              v-model="ingredientForm.item_id"
              filterable
              placeholder="选择食堂食材物料"
              no-data-text="当前范围内暂无可用的食堂食材物料"
              @change="onIngredientItemChange"
            >
              <el-option
                v-for="item in options.material_items"
                :key="item.item_id"
                :label="`${item.item_name}（${item.item_no} / ${item.unit_code}）`"
                :value="item.item_id"
                :disabled="options.ingredients.some(value => value.item_id === item.item_id)"
              />
            </el-select>
          </el-form-item>
          <div v-if="ingredientForm.item_id" class="ingredient-analysis-tools">
            <el-button type="primary" plain :disabled="!ingredientAnalysisCanSubmit"
              @click="requestIngredientEvidence(false)">AI 营养分析</el-button>
            <el-button v-if="ingredientEvidenceJob" :disabled="ingredientAnalysisBusy" @click="refreshIngredientEvidence()">
              刷新分析结果
            </el-button>
          </div>
          <div v-if="ingredientEvidenceJob" class="ingredient-analysis-progress">
            <div class="ingredient-analysis-progress__status" role="status">
              <strong>{{ ingredientJobStatus(ingredientEvidenceJob) }}</strong>
              <span v-if="ingredientAnalysisPending">{{ ingredientJobProgress(ingredientEvidenceJob) }}</span>
            </div>
            <el-progress
              v-if="ingredientAnalysisPending || ['review', 'done'].includes(ingredientEvidenceJob.status_code)"
              aria-label="AI 营养分析进度"
              :aria-valuetext="`${ingredientJobStatus(ingredientEvidenceJob)}，${ingredientJobProgress(ingredientEvidenceJob)}`"
              :percentage="ingredientJobPhaseProgress(ingredientEvidenceJob)"
              :show-text="false"
              :status="ingredientAnalysisPending ? undefined : 'success'"
              :striped="ingredientEvidenceJob.status_code === 'processing'"
              :striped-flow="ingredientEvidenceJob.status_code === 'processing'"
              :stroke-width="8"
            />
          </div>
          <el-alert
            v-if="ingredientAnalysisReview?.message && (!ingredientAnalysisPending || ingredientAnalysisWaitingRetry)"
            :title="ingredientAnalysisReview.message"
            type="warning"
            :closable="false"
            show-icon
          />
          <details v-if="ingredientAnalysisReview?.search_diagnostics?.length" class="ingredient-search-diagnostics">
            <summary>检索说明</summary>
            <ul>
              <li v-for="detail in ingredientAnalysisReview.search_diagnostics" :key="detail">{{ detail }}</li>
            </ul>
          </details>
          <div v-if="ingredientAnalysisReview?.source_url || ingredientCandidateRows.length" class="ingredient-review-source">
            <span>{{ ingredientAnalysisReview?.source_url && ingredientMatchedCount ? "当前来源" : "待核对来源" }}</span>
            <span v-if="ingredientAnalysisReview?.source_url" class="ingredient-current-source">
              <span v-if="ingredientSourceProvider">{{ ingredientSourceProvider }} · </span>
              <el-link
                :href="ingredientAnalysisReview.source_url"
                :title="ingredientAnalysisReview.source_description || undefined"
                target="_blank"
                rel="noopener noreferrer"
                type="primary"
              >
                {{ ingredientSourceLabel }}
              </el-link>
            </span>
            <span v-if="ingredientAnalysisReview?.source_confirmed">已记住此来源</span>
          </div>
          <small v-if="ingredientAnalysisReview?.match_reason">{{ ingredientAnalysisReview.match_reason }}</small>
        </div>

        <section v-if="ingredientCandidateRows.length"
          class="ingredient-section ingredient-candidate-comparison" aria-label="候选来源对比"
        >
          <div class="ingredient-candidate-scroll" tabindex="0" aria-label="候选来源对比表">
            <table class="ingredient-candidate-table">
              <thead>
                <tr>
                  <th scope="col">原始条目</th>
                  <th scope="col">计量口径</th>
                  <th v-for="field in ingredientComparisonFields" :key="field.key" scope="col">{{ field.label }}</th>
                  <th scope="col">核对结果</th>
                </tr>
              </thead>
              <tbody v-for="{ candidate, key, details, hasDetails, canApply, isCurrent } in ingredientCandidateRows" :key="key">
                <tr :class="{ 'ingredient-candidate-current': isCurrent }">
                  <th scope="row">
                    <el-link v-if="candidate.source_url" :href="candidate.source_url" :title="candidate.nutrient_source || undefined"
                      target="_blank" rel="noopener noreferrer" type="primary"
                    >
                      {{ candidate.source_description_zh || candidate.source_description }}
                    </el-link>
                    <span v-else>{{ candidate.source_description_zh || candidate.source_description }}</span>
                  </th>
                  <td>{{ candidate.basis }}</td>
                  <td v-for="field in ingredientComparisonFields" :key="field.key"
                    :title="candidate.nutrient_issues[field.key]?.candidates.map(value => value.excerpt || value.source_name).join('；')">
                    {{ ingredientComparisonValue(candidate, field.key) }}
                  </td>
                  <td>
                    <div class="ingredient-candidate-actions">
                      <span v-if="isCurrent" ref="ingredientAdoptedStatus" tabindex="-1">
                        <el-tag type="success" size="small">
                          {{ candidate.source_confirmed || candidate.source_url === ingredientSelectedSourceUrl ? "已采用" : "已预填" }}
                        </el-tag>
                      </span>
                      <el-button v-else-if="canApply"
                        link type="primary" :disabled="ingredientAnalysisBusy" @click="applyIngredientCandidate(candidate)"
                      >
                        采用
                      </el-button>
                      <el-tag v-else type="warning" size="small">{{ candidate.match_code === "reference" ? "仅供参考" : "待核对" }}</el-tag>
                      <el-popover
                        v-if="hasDetails"
                        trigger="click"
                        role="dialog"
                        placement="right-start"
                        width="min(300px, calc(100vw - 24px))"
                        :title="`${candidate.source_description_zh || candidate.source_description}详情`"
                        :disabled="!ingredientVisible"
                        @before-enter="ingredientCandidateDetailsOpen = key"
                        @before-leave="closeIngredientCandidateDetails(key)"
                      >
                        <template #reference>
                          <el-button link type="primary">{{ ingredientCandidateDetailsOpen === key ? "收起" : "展开" }}</el-button>
                        </template>
                        <div class="ingredient-candidate-detail">
                          <p v-if="candidate.source_confirmed" class="ingredient-candidate-origin">已确认来源</p>
                          <p v-if="candidate.nutrient_source" class="ingredient-candidate-origin">{{ candidate.nutrient_source.split(' · ')[0] }}</p>
                          <p v-for="warning in candidate.warnings" :key="warning">{{ warning }}</p>
                          <ul v-if="details.length" aria-label="其他营养成分及原文说明">
                            <li v-for="line in details" :key="line">{{ line }}</li>
                          </ul>
                        </div>
                      </el-popover>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <div class="ingredient-panels">
          <section class="ingredient-section" aria-labelledby="ingredient-purchase-heading">
            <div class="ingredient-section__heading">
              <h3 id="ingredient-purchase-heading">基础与采购参数</h3>
              <p>可食率、损耗率按 0–1 填写，如 0.85 表示 85%</p>
            </div>
            <div class="ingredient-grid ingredient-grid--two">
              <el-form-item label="食材分类">
                <el-input v-model="ingredientForm.food_category" />
              </el-form-item>
              <el-form-item v-for="field in ingredientPurchaseFields" :key="field.key" :label="field.label">
                <el-input-number
                  :model-value="ingredientForm[field.key]"
                  :min="field.min"
                  :max="field.max"
                  :controls="false"
                  inputmode="decimal"
                  @update:model-value="setIngredientNumber(field.key, $event, field.decimals)"
                />
              </el-form-item>
            </div>
            <p v-if="!ingredientForm.id" class="ingredient-section__note">散称默认按 1 斤向上取整，包装按整包装采购</p>
          </section>

          <section class="ingredient-section" aria-labelledby="ingredient-nutrition-heading">
            <div class="ingredient-section__heading">
              <h3 id="ingredient-nutrition-heading">营养成分</h3>
              <p>每 100 克可食部分的营养含量</p>
              <p v-if="ingredientAnalysisReview && !ingredientAnalysisPending">已找到 {{ ingredientMatchedCount }} / {{ nutrientFields.length }} 项</p>
            </div>
            <div class="ingredient-grid ingredient-grid--nutrition">
              <el-form-item v-for="field in nutrientFields" :key="field.key" :label="field.label">
                <el-input-number
                  :model-value="ingredientForm[field.key]"
                  :min="0"
                  :controls="false"
                  inputmode="decimal"
                  @update:model-value="setIngredientNumber(field.key, $event, 3)"
                />
                <div v-if="ingredientAnalysisReview && !ingredientAnalysisPending" class="ingredient-evidence">
                  <template v-if="ingredientAnalysisReview.nutrient_issues?.[field.key]">
                    <span class="ingredient-evidence__issue">
                      {{ ingredientAnalysisReview.nutrient_issues[field.key].reason === "range" ? "原文为区间" : "来源数值不一致" }}
                    </span>
                    <template v-for="(candidate, index) in ingredientAnalysisReview.nutrient_issues[field.key].candidates" :key="index">
                      <el-link v-if="candidate.source_url" :href="candidate.source_url" :title="candidate.excerpt || candidate.source_name"
                        target="_blank" rel="noopener noreferrer" type="primary"
                      >{{ ingredientEvidenceLabel(candidate) }}</el-link>
                      <span v-else :title="candidate.excerpt || undefined">{{ ingredientEvidenceLabel(candidate) }}</span>
                    </template>
                  </template>
                  <template v-else-if="ingredientShownEvidence[field.key]">
                    <el-link v-if="ingredientShownEvidence[field.key].source_url" :href="ingredientShownEvidence[field.key].source_url"
                      :title="ingredientShownEvidence[field.key].excerpt || ingredientShownEvidence[field.key].source_name"
                      target="_blank" rel="noopener noreferrer" type="primary"
                    >{{ ingredientShownEvidence[field.key].source_name }}</el-link>
                    <span v-else :title="ingredientShownEvidence[field.key].excerpt || undefined">{{ ingredientShownEvidence[field.key].source_name }}</span>
                  </template>
                  <span v-else-if="ingredientAnalysisReview.nutrients?.[field.key] != null && ingredientForm[field.key] != null">
                    AI 建议 {{ toNumber(ingredientAnalysisReview.nutrients[field.key]) }}
                  </span>
                  <span v-else-if="ingredientForm[field.key] == null">暂无可核对数据</span>
                </div>
              </el-form-item>
            </div>
          </section>
        </div>

        <section class="ingredient-section" aria-labelledby="ingredient-source-heading">
          <div class="ingredient-section__heading">
            <h3 id="ingredient-source-heading">来源与备注</h3>
          </div>
          <div class="ingredient-grid ingredient-grid--two">
            <el-form-item label="数据来源">
              <el-input
                v-model="ingredientForm.nutrient_source"
                placeholder="食物成分表、检测报告等"
              />
            </el-form-item>
            <el-form-item label="备注">
              <el-input
                v-model="ingredientForm.remark"
                type="textarea"
                :rows="2"
                resize="vertical"
                placeholder="食材规格、适用范围等"
              />
            </el-form-item>
          </div>
          <div v-if="ingredientForm.item_id" class="ingredient-source-tools">
            <el-button :disabled="!ingredientAnalysisCanSubmit" @click="ingredientSourceEntryOpen = !ingredientSourceEntryOpen">
              {{ ingredientSourceEntryOpen ? "收起来源输入" : "补充来源" }}
            </el-button>
          </div>
          <div v-if="ingredientForm.item_id && ingredientSourceEntryOpen" class="ingredient-source-entry">
            <el-form-item label="原始网页链接或营养标签文字">
              <el-input v-model="ingredientSourceEntry" type="textarea" :rows="3" maxlength="4000"
                placeholder="粘贴已配置的公开网页链接，或粘贴标明每 100 克的标签文字，每项营养成分单独一行"
              />
            </el-form-item>
            <el-button type="primary" :loading="ingredientAnalysisBusy" :disabled="!ingredientAnalysisCanSubmit || !ingredientSourceEntry.trim()"
              @click="requestIngredientEvidence(true)">提交来源</el-button>
          </div>
        </section>
      </el-form>
      <template #footer>
        <div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button data-action="neutral" @click="ingredientVisible = false">取消</el-button>
            <el-button
              data-action="primary"
              type="primary"
              :loading="savingIngredient"
              @click="submitIngredient"
            >{{ ingredientAnalysisSelection ? "确认采用并保存" : "保存" }}</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="nutritionOptimizeVisible"
      title="营养智能优化预览"
      width="980px"
      destroy-on-close
      append-to-body
    >
      <template v-if="nutritionOptimizePreview">
        <el-alert
          :type="nutritionOptimizePreview.can_apply ? 'success' : 'warning'"
          :closable="false"
          show-icon
          :title="nutritionOptimizePreview.message"
        />
        <div class="optimize-metrics">
          <div>
            <span>优化日期</span>
            <strong
              >{{
                nutritionOptimizePreview.summary.target_date_count
              }}
              天</strong
            >
          </div>
          <div>
            <span>营养达标</span>
            <strong>
              {{ nutritionOptimizePreview.summary.before_passed_count }} →
              {{ nutritionOptimizePreview.summary.after_passed_count }} 天
            </strong>
          </div>
          <div>
            <span>预计采购</span>
            <strong>
              {{
                formatMoney(
                  nutritionOptimizePreview.summary.before_estimated_amount,
                )
              }}
              →
              {{
                formatMoney(
                  nutritionOptimizePreview.summary.after_estimated_amount,
                )
              }}
            </strong>
          </div>
          <div>
            <span>优化后预算余额</span>
            <strong>{{
              formatMoney(nutritionOptimizePreview.summary.budget_remaining)
            }}</strong>
          </div>
        </div>
        <ReListTable
          list-key="index-5"
          :list-controls="false"
          v-if="nutritionOptimizePreview.changes.length"
          :data="nutritionOptimizePreview.changes"
          border
          max-height="360"
        >
          <el-table-column prop="date" label="日期" width="110" />
          <el-table-column prop="meal_type" label="餐次/类别" width="150">
            <template #default="{ row }">
              {{ mealLabel(row.meal_type) }} · {{ slotLabel(row.slot_type) }}
            </template>
          </el-table-column>
          <el-table-column
            prop="before_recipe_name"
            label="优化前"
            min-width="150"
          />
          <el-table-column
            prop="after_recipe_name"
            label="优化后"
            min-width="150"
          />
          <el-table-column label="选择比例" width="145">
            <template #default="{ row }">
              {{ percent(row.before_selection_ratio) }} →
              {{ percent(row.after_selection_ratio) }}
            </template>
          </el-table-column>
          <el-table-column label="每份用量" width="145">
            <template #default="{ row }">
              {{ percent(row.before_portion_factor ?? 1) }} → {{ percent(row.after_portion_factor ?? 1) }}
            </template>
          </el-table-column>
        </ReListTable>
        <el-empty
          v-else
          description="当前候选菜谱中没有找到更优组合"
          :image-size="80"
        />
        <div
          v-if="nutritionOptimizePreview.remaining_issues.length"
          class="nutrition-optimize-diagnostics"
        >
          <el-alert
            v-for="item in nutritionOptimizePreview.remaining_issues"
            :key="item.date"
            class="menu-adjust-alert"
            type="warning"
            :closable="false"
            show-icon
            :title="`${item.date} 仍未达标：${item.items.join('、')}`"
            :description="item.reason"
          />
        </div>
        <p class="standard-note">
          确认应用后将重新计算采购明细和预算，已手工调整的计划买量、实际买量及单价会被重置。
        </p>
      </template>
      <template #footer>
        <el-button data-action="neutral" @click="nutritionOptimizeVisible = false">关闭</el-button>
        <el-button
          data-action="success"
          type="primary"
          :disabled="!nutritionOptimizePreview?.can_apply"
          :loading="nutritionOptimizeApplying"
          @click="applyNutritionOptimization"
        >
          确认应用
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="menuAdjustVisible"
      :title="`${adjustedDay?.date ?? ''} 调整菜谱构成`"
      width="1080px"
      destroy-on-close
      append-to-body
    >
      <el-alert
        class="menu-adjust-alert"
        type="warning"
        :closable="false"
        show-icon
        title="保存后会重新计算采购明细、预算和营养分析，采购页中手工调整的计划买量、实际买量和单价将被重置。"
      />
      <el-alert
        v-if="adjustedNutritionRow && !adjustedNutritionRow.compliance.passed"
        class="menu-adjust-alert"
        type="info"
        :closable="false"
        :title="`当前未达标项：${nutritionIssueLabels(adjustedNutritionRow).join('、')}`"
      />
      <div
        v-for="meal in adjustedDay?.meals ?? []"
        :key="meal.meal_type"
        class="menu-adjust-meal"
      >
        <div class="meal-heading">
          <strong>{{ mealLabel(meal.meal_type) }}</strong>
          <span>
            学生
            {{ meal.student_male_count + meal.student_female_count }} 人，教职工
            {{ meal.staff_count }} 人
          </span>
        </div>
        <ReListTable
          list-key="index-6"
          :list-controls="false"
          :data="meal.dishes"
          border
          size="small"
        >
          <el-table-column prop="slot_type" label="类别" width="100">
            <template #default="{ row }">{{
              slotLabel(row.slot_type)
            }}</template>
          </el-table-column>
          <el-table-column prop="audience" label="适用人群" width="100">
            <template #default="{ row }">{{
              audienceLabel(row.audience)
            }}</template>
          </el-table-column>
          <el-table-column label="菜谱" min-width="250">
            <template #default="{ row }">
              <el-select
                v-model="row.recipe_id"
                filterable
                style="width: 100%"
                @change="onAdjustedRecipeChange(row)"
              >
                <el-option
                  v-for="option in recipeCandidates(meal.meal_type, row)"
                  :key="option.id"
                  :label="option.recipe_name"
                  :value="option.id"
                />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="选择比例" width="145">
            <template #default="{ row }">
              <el-input-number
                v-model="row.selection_percent"
                :min="0.01"
                :max="100"
                :precision="2"
                :step="5"
                controls-position="right"
              />
            </template>
          </el-table-column>
          <el-table-column label="每份用量倍数" width="160">
            <template #default="{ row }">
              <el-input-number v-model="row.portion_factor" :min="0.5" :max="1.5" :precision="2" :step="0.1" controls-position="right" />
            </template>
          </el-table-column>
          <el-table-column
            prop="recipe_id"
            label="单份营养参考"
            min-width="220"
          >
            <template #default="{ row }">
              能量
              {{
                formatNumber(toNumber(selectedRecipeNutrition(row.recipe_id).energy_kcal) * (row.portion_factor ?? 1))
              }}
              kcal， 钙
              {{
                formatNumber(toNumber(selectedRecipeNutrition(row.recipe_id).calcium_mg) * (row.portion_factor ?? 1))
              }}
              mg
            </template>
          </el-table-column>
        </ReListTable>
        <div class="ratio-checks">
          <span v-for="slot in mealRatioChecks(meal)" :key="slot.key">
            {{ slotLabel(slot.slot_type) }}（{{
              audienceLabel(slot.audience)
            }}）：{{ formatNumber(slot.actual, 2) }}% / 应为
            {{ formatNumber(slot.expected, 2) }}%
          </span>
        </div>
      </div>
      <template #footer>
        <el-button data-action="neutral" @click="menuAdjustVisible = false">取消</el-button>
        <el-button
          data-action="warning"
          type="primary"
          :loading="menuAdjustSaving"
          @click="saveMenuAdjust"
        >
          保存并重新计算
        </el-button>
      </template>
    </el-dialog>

    <DailyProcurementDialog v-model="dailyGenerateVisible" :source="currentPlan" :initial-date="dailyInitialDate" @generated="onDailyGenerated" />

    <el-drawer
      v-model="planVisible"
      size="min(1280px, 92vw)"
      destroy-on-close
      class="plan-drawer"
    >
      <template #header>
        <div v-if="currentPlan" class="drawer-title">
          <div>
            <strong>{{ currentPlan.plan_name }}</strong>
            <span
              >{{ currentPlan.plan_no }} · {{ currentPlan.start_date }} 至
              {{ currentPlan.end_date }}</span
            >
          </div>
          <span class="drawer-status-tags">
            <el-tag :type="statusType(currentPlan.status_code)">
              计划：{{ statusLabel(currentPlan.status_code) }}
            </el-tag>
            <el-tag
              :type="
                procurementStatusType(
                  currentPlan.procurement_execution_status_code,
                )
              "
            >
              采购：{{
                procurementStatusLabel(
                  currentPlan.procurement_execution_status_code,
                )
              }}
            </el-tag>
          </span>
        </div>
      </template>
      <div
        v-if="currentPlan"
        id="canteen-plan-print"
        v-loading="detailLoading"
        class="plan-detail"
      >
        <div class="detail-actions no-print">
          <ActionButton v-if="canGenerateDaily" intent="create" @click="openDailyGenerate()">生成日采购计划</ActionButton>
          <el-button v-if="currentPlan.source_plan_id" @click="openPlan(currentPlan.source_plan_id, 'daily')">查看来源菜谱</el-button>
          <el-button
            data-action="success"
            v-if="
              currentPlan.status_code === 'draft' &&
              hasPerms('canteen_plan:confirm')
            "
            type="success"
            :disabled="!currentPlan.source_plan_id && !currentPlan.nutrition_snapshot.overall_passed"
            @click="setCurrentPlanStatus('confirmed')"
            >确认计划</el-button
          >
          <el-button
            data-action="warning"
            v-if="
              currentPlan.status_code === 'confirmed' &&
              hasPerms('canteen_plan:confirm')
            "
            @click="setCurrentPlanStatus('draft')"
            >撤回确认</el-button
          >
          <el-button
            data-action="warning"
            v-if="
              (currentPlan.status_code === 'purchasing' || (currentPlan.source_plan_id && currentPlan.status_code === 'confirmed')) &&
              hasPerms('canteen_plan:cancel')
            "
            type="warning"
            @click="cancelCurrentPlan"
            >取消计划</el-button
          >
          <el-button
            data-action="primary"
            v-if="
              ['confirmed', 'purchasing'].includes(currentPlan.status_code) &&
              !isDailyMenuPlan &&
              canCreateInbound
            "
            type="primary"
            :loading="creatingInbound"
            @click="handleCreateInbound"
            >生成采购入库草稿</el-button
          >
        </div>
        <div class="metric-grid">
          <article>
            <span>周期预算</span
            ><strong>{{ formatMoney(currentPlan.budget_amount) }}</strong>
          </article>
          <article>
            <span>预计采购</span
            ><strong>{{ formatMoney(currentPlan.estimated_amount) }}</strong>
          </article>
          <article>
            <span>预算结余</span
            ><strong
              :class="{ danger: toNumber(currentPlan.budget_remaining) < 0 }"
              >{{ formatMoney(currentPlan.budget_remaining) }}</strong
            >
          </article>
          <article>
            <span>营养校验</span
            ><strong
              :class="
                currentPlan.nutrition_snapshot.overall_passed
                  ? 'success'
                  : 'warning'
              "
              >{{
                currentPlan.nutrition_snapshot.overall_passed
                  ? "符合参考范围"
                  : "存在待调整项"
              }}</strong
            >
          </article>
        </div>
        <el-alert
          v-if="currentPlan.nutrition_snapshot.warning"
          :title="currentPlan.nutrition_snapshot.warning"
          type="warning"
          show-icon
          :closable="false"
          class="section-alert"
        />
        <el-tabs :key="currentPlan.id" v-model="detailTab">
          <el-tab-pane v-if="!currentPlan.source_plan_id" label="每日采购" name="daily">
            <el-alert title="以下按菜谱人数测算每日采购，库存和取整余量按日期结转。在途食材按供餐前到货测算，请核对到货时间。确认菜谱后，可按当天实际人数生成日采购草稿。" type="info" :closable="false" show-icon class="section-alert" />
            <el-table v-if="currentPlan.generation_config.daily_procurement_forecast?.length" :data="currentPlan.generation_config.daily_procurement_forecast" row-key="date" class="erp-query-form">
              <el-table-column type="expand">
                <template #default="{ row }">
                  <el-table :data="row.lines" size="small" border>
                    <el-table-column prop="item_name" label="食材" min-width="130" />
                    <el-table-column prop="gross_requirement_kg" label="含损耗需求（kg）" min-width="150" />
                    <el-table-column prop="available_stock_kg" label="可用及结转库存（kg）" min-width="175" />
                    <el-table-column prop="in_transit_kg" label="在途量（kg）" min-width="125" />
                    <el-table-column prop="suggested_purchase_jin" label="建议采购（斤）" min-width="130" />
                    <el-table-column prop="unit_price_per_kg" label="单价（元/kg）" min-width="130" />
                    <el-table-column prop="estimated_amount" label="金额（元）" min-width="110" />
                  </el-table>
                </template>
              </el-table-column>
              <el-table-column prop="date" label="供餐日期" width="135" />
              <el-table-column label="测算采购金额（元）" min-width="160"><template #default="{ row }">{{ formatMoney(row.estimated_amount) }}</template></el-table-column>
              <el-table-column label="操作" min-width="140"><template #default="{ row }">
                <el-button v-if="canGenerateDaily" link type="primary" @click="openDailyGenerate(row.date)">按当天人数生成采购</el-button>
                <span v-else>展开查看食材明细</span>
              </template></el-table-column>
            </el-table>
            <ReListTable list-key="canteen-daily-procurement" :list-controls="false" :data="currentPlan.daily_plans ?? []" stripe>
              <el-table-column prop="start_date" label="采购日期" width="130" />
              <el-table-column prop="plan_no" label="日采购编号" min-width="190" />
              <el-table-column label="预计金额（元）" width="150"><template #default="{ row }">{{ formatMoney(row.estimated_amount) }}</template></el-table-column>
              <el-table-column label="状态" width="110"><template #default="{ row }">{{ statusLabel(row.status_code) }}</template></el-table-column>
              <el-table-column label="采购状态" width="110"><template #default="{ row }">{{ procurementStatusLabel(row.procurement_execution_status_code) }}</template></el-table-column>
              <el-table-column label="操作" width="260"><template #default="{ row }">
                <el-button link type="primary" @click="openPlan(row.id, 'purchase')">查看</el-button>
                <el-button v-if="row.status_code === 'draft' && canGenerateDaily && hasPerms('canteen_plan:update')" link type="primary" @click="openDailyGenerate(row.start_date)">调整人数重算</el-button>
                <el-button v-if="row.status_code === 'draft' && hasPerms('canteen_plan:delete')" data-list-action="delete" link type="danger" @click="removePlan(row)">删除</el-button>
              </template></el-table-column>
            </ReListTable>
          </el-tab-pane>
          <el-tab-pane label="每日菜谱" name="menu">
            <div class="tab-print-actions no-print">
              <el-button data-action="export" type="primary" plain @click="printTab('menu')">
                打印每日菜谱
              </el-button>
            </div>
            <div id="print-daily-menu" class="weekly-menu-print">
              <section
                v-for="(page, pageIndex) in weeklyMenuPages"
                :key="page.days[0]?.date ?? pageIndex"
                class="weekly-menu-sheet"
              >
                <header class="weekly-menu-header">
                  <h2>{{ weeklyMenuTitle }}</h2>
                  <p>
                    {{ weeklyMenuRuleSummary }}
                    <span v-if="weeklyMenuPages.length > 1" class="page-number">
                      第 {{ pageIndex + 1 }} / {{ weeklyMenuPages.length }} 页
                    </span>
                  </p>
                </header>

                <table
                  v-for="meal in page.meals"
                  :key="meal.mealType"
                  class="weekly-menu-table"
                >
                  <colgroup>
                    <col v-for="day in page.days" :key="day.date" />
                    <col class="menu-category-column" />
                  </colgroup>
                  <thead>
                    <tr class="meal-title-row">
                      <th :colspan="page.days.length + 1">
                        {{ meal.label }}
                      </th>
                    </tr>
                    <tr>
                      <th v-for="day in page.days" :key="day.date">
                        {{ formatMenuDate(day.date) }}
                      </th>
                      <th rowspan="2">备注</th>
                    </tr>
                    <tr>
                      <th v-for="day in page.days" :key="day.date">
                        星期{{ weekdayLabel(day.weekday) }}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="row in meal.rows" :key="row.key">
                      <td v-for="(dish, index) in row.dishes" :key="index">
                        {{ dish || "—" }}
                      </td>
                      <td
                        v-if="row.slotRowIndex === 0"
                        :rowspan="row.slotRowCount"
                        class="menu-category-cell"
                      >
                        {{ row.categoryLabel }}
                      </td>
                    </tr>
                  </tbody>
                </table>

                <footer class="weekly-menu-footer">
                  {{ weeklyMenuFooter }}
                </footer>
              </section>
              <div class="signature-row">
                <span>开单人签字：____________</span>
                <span>复核人签字：____________</span>
                <span>入库人签字：____________</span>
                <span>日期：______年____月____日</span>
              </div>
            </div>
          </el-tab-pane>
          <el-tab-pane :label="currentPlan.source_plan_id ? '日采购清单' : '周期采购测算'" name="purchase">
            <el-alert v-if="isDailyMenuPlan" title="这里是周期预算测算。请在“每日采购”中按当天人数生成日采购计划，再办理采购入库。" type="info" :closable="false" show-icon class="section-alert" />
            <div class="tab-print-actions purchase-toolbar no-print">
              <el-button data-action="export" type="primary" plain @click="printTab('purchase')">
                打印采购计划
              </el-button>
              <template v-if="canEditPurchase">
                <el-button :disabled="!selectedPurchaseLines.length" @click="fillSelectedActualPurchase">选中项按计划买量填充</el-button>
                <el-button type="primary" :loading="savingPurchase" @click="saveProcurement">保存买量与价格</el-button>
              </template>
            </div>
            <div id="print-purchase-plan" class="tab-print-section">
              <header class="tab-print-header print-only">
                <h2>{{ currentPlan.plan_name }}</h2>
                <p>
                  采购计划 · {{ currentPlan.start_date }} 至
                  {{ currentPlan.end_date }}
                </p>
              </header>
              <div class="screen-only">
                <ReListTable
                  list-key="index-7"
                  :list-controls="false"
                  :data="currentPlan.procurement_snapshot"
                  class="purchase-plan-table"
                  row-key="item_id"
                  stripe
                  border
                  show-summary
                  :summary-method="purchaseSummary"
                  @selection-change="handlePurchaseSelectionChange"
                >
                  <el-table-column
                    type="selection"
                    width="48"
                    fixed="left"
                    :selectable="purchaseRowSelectable"
                  />
                  <el-table-column
                    prop="food_category"
                    label="分类"
                    min-width="72"
                    fixed="left"
                  />
                  <el-table-column
                    prop="item_name"
                    label="食材"
                    min-width="100"
                    fixed="left"
                  />
                  <el-table-column
                    v-for="field in procurementBasisColumns"
                    :key="field.key"
                    :prop="field.key"
                    :label="field.label"
                    min-width="144"
                    align="right"
                  >
                    <template #default="{ row }">{{ procurementBasisValue(row, field.key) }}</template>
                  </el-table-column>
                  <el-table-column
                    prop="suggested_purchase_jin"
                    label="建议买量（斤）"
                    min-width="190"
                    align="right"
                  >
                    <template #default="{ row }">
                      <div class="purchase-suggestion">
                        <span>{{ formatNumber(row.suggested_purchase_jin) }}</span>
                        <el-tag :type="procurementReason(row).type" size="small">{{ procurementReason(row).label }}</el-tag>
                      </div>
                    </template>
                  </el-table-column>
                  <el-table-column prop="planned_purchase_jin" label="计划买量（斤）" min-width="132">
                    <template #default="{ row }">
                      <el-input-number
                        v-model="row.planned_purchase_jin"
                        class="purchase-number-input"
                        :min="0"
                        :precision="row.is_whole_package_purchase ? 6 : 2"
                        :step="row.is_whole_package_purchase ? 2 * toNumber(row.stock_unit_to_kg) : 1"
                        size="small"
                        :disabled="!canEditPurchase"
                      />
                    </template>
                  </el-table-column>
                  <el-table-column prop="actual_purchase_jin" label="实际买量（斤）" min-width="132">
                    <template #default="{ row }">
                      <el-input-number
                        v-model="row.actual_purchase_jin"
                        class="purchase-number-input"
                        :min="0"
                        :precision="row.is_whole_package_purchase ? 6 : 2"
                        :step="row.is_whole_package_purchase ? 2 * toNumber(row.stock_unit_to_kg) : 1"
                        size="small"
                        :disabled="!canEditPurchase"
                      />
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="inbound_jin"
                    label="已入库（斤）"
                    min-width="120"
                    align="right"
                  >
                    <template #default="{ row }">{{
                      formatNumber(row.inbound_jin)
                    }}</template>
                  </el-table-column>
                  <el-table-column label="单价（元/kg）" min-width="132">
                    <template #default="{ row }">
                      <el-input-number
                        v-model="row.unit_price_per_kg"
                        class="purchase-number-input"
                        :min="0"
                        :precision="2"
                        size="small"
                        :disabled="!canEditPurchase"
                      />
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="estimated_amount"
                    label="金额"
                    min-width="96"
                    align="right"
                  >
                    <template #default="{ row }">{{
                      formatMoney(procurementLineAmountValue(row as ProcurementLine))
                    }}</template>
                  </el-table-column>
                </ReListTable>
              </div>
              <table class="business-print-table print-only">
                <thead>
                  <tr>
                    <th>分类</th>
                    <th>食材</th>
                    <th v-for="field in procurementBasisColumns" :key="field.key">{{ field.label }}</th>
                    <th>建议买量（斤）</th>
                    <th>计划买量（斤）</th>
                    <th>实际买量（斤）</th>
                    <th>已入库（斤）</th>
                    <th>单价（元/kg）</th>
                    <th>金额（元）</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="line in currentPlan.procurement_snapshot"
                    :key="line.item_id"
                  >
                    <td>{{ line.food_category }}</td>
                    <td>{{ line.item_name }}</td>
                    <td v-for="field in procurementBasisColumns" :key="field.key">{{ procurementBasisValue(line, field.key) }}</td>
                    <td>{{ formatNumber(line.suggested_purchase_jin) }}<br />{{ procurementReason(line).label }}</td>
                    <td>{{ formatNumber(line.planned_purchase_jin) }}</td>
                    <td>{{ optionalNumber(line.actual_purchase_jin) }}</td>
                    <td>{{ formatNumber(line.inbound_jin) }}</td>
                    <td>{{ formatNumber(line.unit_price_per_kg) }}</td>
                    <td>{{ procurementLineAmount(line) }}</td>
                  </tr>
                </tbody>
                <tfoot>
                  <tr>
                    <th colspan="2">合计</th>
                    <td v-for="field in procurementBasisColumns" :key="field.key">{{ procurementTotal(field.key, false, 3) }}</td>
                    <td>{{ procurementTotal("suggested_purchase_jin") }}</td>
                    <td>{{ procurementTotal("planned_purchase_jin") }}</td>
                    <td>{{ procurementTotal("actual_purchase_jin", true) }}</td>
                    <td>{{ procurementTotal("inbound_jin") }}</td>
                    <td>—</td>
                    <td>{{ procurementAmountTotal }}</td>
                  </tr>
                </tfoot>
              </table>
              <div class="signature-row">
                <span>开单人签字：________________</span>
                <span>复核人签字：________________</span>
                <span>入库人签字：________________</span>
                <span>日期：______年____月____日</span>
              </div>
            </div>
          </el-tab-pane>
          <el-tab-pane label="营养分析" name="nutrition">
            <div class="tab-print-actions no-print">
              <el-button data-action="export" type="primary" plain @click="printTab('nutrition')">
                打印营养分析
              </el-button>
            </div>
            <div id="print-nutrition-analysis" class="tab-print-section">
              <header class="tab-print-header print-only">
                <h2>{{ currentPlan.plan_name }}</h2>
                <p>
                  营养分析 · {{ currentPlan.start_date }} 至
                  {{ currentPlan.end_date }}
                </p>
              </header>
              <div
                v-if="
                  !currentPlan.source_plan_id && currentPlan.status_code === 'draft' &&
                  hasPerms('canteen_plan:update')
                "
                class="table-actions no-print"
              >
                <el-button
                  data-action="primary"
                  type="primary"
                  :loading="nutritionOptimizingTarget === 'all'"
                  :disabled="
                    Boolean(nutritionOptimizingTarget) &&
                    nutritionOptimizingTarget !== 'all'
                  "
                  @click="previewNutritionOptimization()"
                >
                  一键优化全部未达标日期
                </el-button>
                <span>系统会先生成优化预览，确认后才更新菜谱和采购计划。</span>
              </div>
              <div class="screen-only">
                <ReListTable
                  list-key="index-8"
                  :list-controls="false"
                  :data="currentPlan.nutrition_snapshot.days"
                  stripe
                  border
                >
                  <el-table-column prop="date" label="日期" width="120" />
                  <el-table-column
                    prop="compliance"
                    label="结论"
                    width="100"
                    align="center"
                  >
                    <template #default="{ row }"
                      ><el-tag
                        :type="row.compliance.passed ? 'success' : 'warning'"
                        >{{ row.compliance.passed ? "达标" : "需调整" }}</el-tag
                      ></template
                    >
                  </el-table-column>
                  <el-table-column label="未达标项" min-width="180">
                    <template #default="{ row }">
                      <span v-if="row.compliance.passed">—</span>
                      <span v-else class="nutrition-issues">{{
                        nutritionIssueLabels(row).join("、") || "请核对营养构成"
                      }}</span>
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="actual"
                    label="能量 kcal"
                    width="150"
                    align="right"
                  >
                    <template #default="{ row }"
                      >{{ formatNumber(row.actual.energy_kcal) }} /
                      {{ formatNumber(row.target.energy_kcal) }}</template
                    >
                  </el-table-column>
                  <el-table-column
                    prop="actual"
                    label="蛋白质 g"
                    width="145"
                    align="right"
                  >
                    <template #default="{ row }"
                      >{{ formatNumber(row.actual.protein_g) }} /
                      {{ formatNumber(row.target.protein_g) }}</template
                    >
                  </el-table-column>
                  <el-table-column
                    prop="compliance"
                    label="脂肪供能比"
                    width="130"
                    align="right"
                  >
                    <template #default="{ row }">{{
                      percent(row.compliance.items.fat_energy_ratio?.actual)
                    }}</template>
                  </el-table-column>
                  <el-table-column
                    prop="compliance"
                    label="碳水供能比"
                    width="130"
                    align="right"
                  >
                    <template #default="{ row }">{{
                      percent(
                        row.compliance.items.carbohydrate_energy_ratio?.actual,
                      )
                    }}</template>
                  </el-table-column>
                  <el-table-column
                    prop="actual"
                    label="钙 mg"
                    width="140"
                    align="right"
                  >
                    <template #default="{ row }"
                      >{{ formatNumber(row.actual.calcium_mg) }} /
                      {{ formatNumber(row.target.calcium_mg) }}</template
                    >
                  </el-table-column>
                  <el-table-column
                    prop="actual"
                    label="铁 mg"
                    width="130"
                    align="right"
                  >
                    <template #default="{ row }"
                      >{{ formatNumber(row.actual.iron_mg) }} /
                      {{ formatNumber(row.target.iron_mg) }}</template
                    >
                  </el-table-column>
                  <el-table-column
                    prop="actual"
                    label="维生素C mg"
                    width="150"
                    align="right"
                  >
                    <template #default="{ row }"
                      >{{ formatNumber(row.actual.vitamin_c_mg) }} /
                      {{ formatNumber(row.target.vitamin_c_mg) }}</template
                    >
                  </el-table-column>
                  <el-table-column
                    v-if="
                      !currentPlan.source_plan_id && currentPlan.status_code === 'draft' &&
                      hasPerms('canteen_plan:update')
                    "
                    label="操作"
                    width="180"
                    fixed="right"
                    class-name="no-print"
                  >
                    <template #default="{ row }">
                      <el-button
                        data-action="primary"
                        v-if="!row.compliance.passed"
                        link
                        type="success"
                        :loading="nutritionOptimizingTarget === row.date"
                        :disabled="
                          Boolean(nutritionOptimizingTarget) &&
                          nutritionOptimizingTarget !== row.date
                        "
                        @click="previewNutritionOptimization(row.date)"
                        >优化当天</el-button
                      >
                      <el-button data-action="edit" link type="primary" @click="openMenuAdjust(row)"
                        >手工调整</el-button
                      >
                    </template>
                  </el-table-column>
                </ReListTable>
              </div>
              <table
                class="business-print-table nutrition-print-table print-only"
              >
                <thead>
                  <tr>
                    <th>日期</th>
                    <th>结论</th>
                    <th>未达标项</th>
                    <th>能量 kcal</th>
                    <th>蛋白质 g</th>
                    <th>脂肪供能比</th>
                    <th>碳水供能比</th>
                    <th>钙 mg</th>
                    <th>铁 mg</th>
                    <th>维生素C mg</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="day in currentPlan.nutrition_snapshot.days"
                    :key="day.date"
                  >
                    <td>{{ day.date }}</td>
                    <td>{{ day.compliance.passed ? "达标" : "需调整" }}</td>
                    <td>
                      {{
                        day.compliance.passed
                          ? "—"
                          : nutritionIssueLabels(day).join("、") ||
                            "请核对营养构成"
                      }}
                    </td>
                    <td>
                      {{ formatNumber(day.actual.energy_kcal) }} /
                      {{ formatNumber(day.target.energy_kcal) }}
                    </td>
                    <td>
                      {{ formatNumber(day.actual.protein_g) }} /
                      {{ formatNumber(day.target.protein_g) }}
                    </td>
                    <td>
                      {{
                        percent(day.compliance.items.fat_energy_ratio?.actual)
                      }}
                    </td>
                    <td>
                      {{
                        percent(
                          day.compliance.items.carbohydrate_energy_ratio
                            ?.actual,
                        )
                      }}
                    </td>
                    <td>
                      {{ formatNumber(day.actual.calcium_mg) }} /
                      {{ formatNumber(day.target.calcium_mg) }}
                    </td>
                    <td>
                      {{ formatNumber(day.actual.iron_mg) }} /
                      {{ formatNumber(day.target.iron_mg) }}
                    </td>
                    <td>
                      {{ formatNumber(day.actual.vitamin_c_mg) }} /
                      {{ formatNumber(day.target.vitamin_c_mg) }}
                    </td>
                  </tr>
                </tbody>
              </table>
              <div class="signature-row">
                <span>开单人签字：________________</span>
                <span>复核人签字：________________</span>
                <span>入库人签字：________________</span>
                <span>日期：______年____月____日</span>
              </div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>
    </el-drawer>
  </main>
  </ReListPresentation>
</template>

<script setup lang="ts">
import { useMenuView } from "@/utils/menuView";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from "vue";
import dayjs from "dayjs";
import type { FormInstance, FormRules, UploadFile } from "element-plus";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import { normalizeDecimalInput } from "@/utils/quantity";
import ArchiveTransfer from "./ArchiveTransfer.vue";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import DailyProcurementDialog from "./DailyProcurementDialog.vue";
import { createPlanningTaskId, isTransientPlanningError, waitForPlanningTask } from "./planningTask";
import {
  batchConfirmRecipes,
  cancelPlan,
  changePlanStatus,
  createPlanInbound,
  deletePlan,
  deleteRecipe,
  downloadBlob,
  downloadMenuTemplate,
  formatMoney,
  formatNumber,
  startGeneratePlan,
  startNutritionOptimization,
  getPlanningTask,
  getCanteenOptions,
  getPlan,
  importMenuPreview,
  listIngredientAnalysisJobs,
  getIngredientAnalysisProgress,
  getIngredientAnalysis,
  submitIngredientAnalysis,
  deleteIngredientProfile,
  listIngredientProfiles,
  listPlans,
  listRecipes,
  optimizePlanNutrition,
  saveIngredientProfile,
  saveRecipe,
  toNumber,
  updatePlanMenu,
  updatePlanProcurement,
  type CanteenOptions,
  type IngredientAnalysisEntry,
  type IngredientAnalysisJob,
  type IngredientAnalysisCandidate,
  type IngredientProfile,
  type NutritionOptimizeResult,
  type PlanDetail,
  type ProcurementLine,
  type PlanStatusTransition,
  type PlanSummary,
  type PlanningTask,
  type Recipe
} from "@plugins/edu/web/src/api/eduCanteenProcurement";

defineOptions({ name: "CanteenProcurementPlan" });

const planningProgress = ref<{ progress: number; message: string }>();
const generationError = ref("");
const planningAbort = new AbortController();
const taskStorageKey = "canteen-planning-active-task";
onBeforeUnmount(() => planningAbort.abort());
function rememberPlanningTask(id: string, kind: "generate" | "optimize", planId?: string, dates: string[] = []) {
  // Only an opaque ID is retained; results remain subject to server authorization.
  try { sessionStorage.setItem(taskStorageKey, JSON.stringify({ id, kind, planId, dates })); } catch { /* Storage may be disabled. */ }
}
function hasSavedPlanningTask() {
  try { return Boolean(sessionStorage.getItem(taskStorageKey)); } catch { return false; }
}
async function startAndWaitForTask<T>(
  start: (requestId: string) => Promise<{ data: PlanningTask<T> }>,
  kind: "generate" | "optimize", planId?: string, dates: string[] = []
): Promise<T> {
  const identifier = createPlanningTaskId();
  rememberPlanningTask(identifier, kind, planId, dates);
  let task: PlanningTask<T> = { id: identifier, status_code: "queued", progress: 0, message: "正在提交计算任务", result: null };
  planningProgress.value = task;
  let awaitingAcknowledgement = false;
  try {
    task = (await start(identifier)).data;
  } catch (error) {
    if (!isTransientPlanningError(error)) {
      try { sessionStorage.removeItem(taskStorageKey); } catch { /* Storage may be disabled. */ }
      planningProgress.value = undefined;
      throw error;
    }
    // The server may have accepted the POST; only read the original ID, never submit again.
    awaitingAcknowledgement = true;
    task.message = "提交响应暂未收到，正在核对原计算任务";
  }
  return waitForTask(task, kind, planId, dates, awaitingAcknowledgement);
}
async function waitForTask<T>(task: PlanningTask<T>, kind: "generate" | "optimize", planId?: string, dates: string[] = [], awaitingAcknowledgement = false) {
  rememberPlanningTask(task.id, kind, planId, dates);
  let terminal = false;
  try {
    return await waitForPlanningTask(task, async id => (await getPlanningTask<T>(id)).data,
      value => {
        planningProgress.value = value;
        terminal = value.status_code === "completed" || value.status_code === "failed";
      }, planningAbort.signal, awaitingAcknowledgement);
  } catch (error) {
    const status = (error as { response?: { status?: number } })?.response?.status;
    if (status === 401 || status === 403 || status === 404) terminal = true;
    throw error;
  } finally {
    if (terminal) {
      try { sessionStorage.removeItem(taskStorageKey); } catch { /* Storage may be disabled. */ }
    }
    planningProgress.value = undefined;
  }
}

const activeTab = useMenuView("plans", ["plans","recipes","ingredients"]);
const options = reactive<CanteenOptions>({
  standard: {},
  auto_menu_rules: [],
  warehouses: [],
  ingredients: [],
  material_items: [],
  recipe_options: [],
  slot_labels: {}
});
const statusOptions = [
  { label: "草稿", value: "draft" },
  { label: "已确认", value: "confirmed" },
  { label: "采购中", value: "purchasing" },
  { label: "已完成", value: "completed" },
  { label: "已取消", value: "cancelled" }
];
const procurementStatusOptions = [
  { label: "未发起", value: "not_started" },
  { label: "采购中", value: "purchasing" },
  { label: "部分入库", value: "partially_received" },
  { label: "采购已作废", value: "voided" },
  { label: "已完成", value: "completed" },
  { label: "已冲销", value: "reversed" }
];
const slotOptions = [
  { label: "早餐", value: "breakfast" },
  { label: "主食", value: "staple" },
  { label: "大荤", value: "big_meat" },
  { label: "二荤", value: "secondary_meat" },
  { label: "小菜", value: "vegetable" },
  { label: "营养汤", value: "soup" }
];
const nutrientFields = [
  { key: "energy_kcal", label: "能量 kcal" },
  { key: "protein_g", label: "蛋白质 g" },
  { key: "fat_g", label: "脂肪 g" },
  { key: "carbohydrate_g", label: "碳水 g" },
  { key: "calcium_mg", label: "钙 mg" },
  { key: "iron_mg", label: "铁 mg" },
  { key: "zinc_mg", label: "锌 mg" },
  { key: "vitamin_a_ug", label: "维生素A μg" },
  { key: "vitamin_b1_mg", label: "维生素B1 mg" },
  { key: "vitamin_b2_mg", label: "维生素B2 mg" },
  { key: "vitamin_c_mg", label: "维生素C mg" },
  { key: "dietary_fiber_g", label: "膳食纤维 g" }
];
const ingredientComparisonFields = nutrientFields.slice(0, 4);
const ingredientReferenceLabels: Record<string, string> = {
  sodium_mg: "钠 mg", potassium_mg: "钾 mg", magnesium_mg: "镁 mg",
  vitamin_e_mg: "维生素 E mg", alpha_te_mg: "α-生育酚当量 mg", saturated_fat_g: "饱和脂肪酸 g",
  monounsaturated_fat_g: "单不饱和脂肪酸 g", polyunsaturated_fat_g: "多不饱和脂肪酸 g",
  saturated_fat_pct: "饱和脂肪酸组成 %", monounsaturated_fat_pct: "单不饱和脂肪酸组成 %",
  polyunsaturated_fat_pct: "多不饱和脂肪酸组成 %"
};

function ingredientComparisonValue(candidate: IngredientAnalysisCandidate, key: string) {
  const issue = candidate.nutrient_issues[key];
  if (issue) return issue.reason === "range" ? "区间" : "有冲突";
  const value = candidate.nutrients[key];
  return value == null ? "—" : String(toNumber(value));
}

function ingredientCandidateDetails(candidate: IngredientAnalysisCandidate) {
  const details = nutrientFields.slice(4).filter(field => candidate.nutrients[field.key] != null)
    .map(field => `${field.label}　${toNumber(candidate.nutrients[field.key])}`);
  for (const [key, label] of Object.entries(ingredientReferenceLabels)) {
    const value = candidate.additional_nutrients[key];
    if (value != null) details.push(`${label}　${toNumber(value)}`);
  }
  for (const issue of Object.values(candidate.nutrient_issues)) {
    for (const evidence of issue.candidates) {
      if (evidence.excerpt) details.push(evidence.excerpt);
    }
  }
  return details;
}

function statusLabel(value: string) {
  return statusOptions.find(item => item.value === value)?.label ?? value;
}
function statusType(value: string) {
  return (
    (
      {
        draft: "info",
        confirmed: "success",
        purchasing: "warning",
        completed: "success",
        cancelled: "danger"
      } as Record<string, any>
    )[value] ?? "info"
  );
}
function procurementStatusLabel(value: string) {
  return (
    procurementStatusOptions.find(item => item.value === value)?.label ?? value
  );
}
function procurementStatusType(value: string) {
  return (
    (
      {
        not_started: "info",
        purchasing: "warning",
        partially_received: "warning",
        voided: "danger",
        completed: "success",
        reversed: "danger"
      } as Record<string, any>
    )[value] ?? "info"
  );
}
function slotLabel(value: string) {
  return slotOptions.find(item => item.value === value)?.label ?? value;
}
function mealLabel(value: string) {
  return (
    (
      {
        breakfast: "早餐",
        lunch: "中餐",
        dinner: "晚餐",
        lunch_dinner: "午晚餐",
        all: "全部餐次"
      } as Record<string, string>
    )[value] ?? value
  );
}
function weekdayLabel(value: number) {
  return ["一", "二", "三", "四", "五", "六", "日"][value - 1] ?? value;
}
function percent(value: any) {
  return value === null || value === undefined
    ? "—"
    : `${(toNumber(value) * 100).toFixed(1).replace(/\.0$/, "")}%`;
}
function audienceLabel(value: string) {
  return (
    (
      { student: "学生", staff: "教职工", both: "学生/教职工" } as Record<
        string,
        string
      >
    )[value] ?? value
  );
}
function nutritionIssueLabels(row: any) {
  const labels: Record<string, string> = {
    energy_kcal: "能量",
    protein_g: "蛋白质",
    calcium_mg: "钙",
    iron_mg: "铁",
    zinc_mg: "锌",
    vitamin_a_ug: "维生素A",
    vitamin_b1_mg: "维生素B1",
    vitamin_b2_mg: "维生素B2",
    vitamin_c_mg: "维生素C",
    dietary_fiber_g: "膳食纤维",
    fat_energy_ratio: "脂肪供能比",
    carbohydrate_energy_ratio: "碳水供能比"
  };
  const issues = Object.entries(row?.compliance?.items ?? {})
    .filter(([, item]: [string, any]) => item?.passed === false)
    .map(([key, item]: [string, any]) => {
      const label = labels[key] ?? key;
      if (item.min !== undefined && item.max !== undefined) {
        return `${label}${toNumber(item.actual) < toNumber(item.min) ? "偏低" : "偏高"}`;
      }
      return `${label}${toNumber(item.ratio) < 1 ? "偏低" : "偏高"}`;
    });
  for (const meal of row?.meals ?? []) {
    issues.push(...nutritionIssueLabels(meal).map(label => `${mealLabel(meal.meal_type)}${label}`));
  }
  return issues;
}

const planLoading = ref(false);
const plans = ref<PlanSummary[]>([]);
const planTotal = ref(0);
const purchaseDateFilter = ref("");
const assistantFilters = ref<Record<string, string | null>>({});
const planQuery = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  status_code: ""
});
async function loadPlans() {
  planLoading.value = true;
  const requestedFilters = { status_code: planQuery.status_code || null };
  try {
    const response = await listPlans({
      ...planQuery,
      plan_kind: "menu",
      start_date: purchaseDateFilter.value || undefined,
      end_date: purchaseDateFilter.value || undefined
    });
    plans.value = response.data.items;
    planTotal.value = response.data.total;
    assistantFilters.value = requestedFilters;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "采购计划加载失败"));
  } finally {
    planLoading.value = false;
  }
}

const recipeLoading = ref(false);
const recipes = ref<Recipe[]>([]);
const recipeTotal = ref(0);
const selectedRecipes = ref<Recipe[]>([]);
const batchConfirmingRecipes = ref(false);
const recipeQuery = reactive<any>({
  page: 1,
  page_size: 20,
  keyword: "",
  slot_type: "",
  confirmed: undefined
});
async function loadRecipes() {
  recipeLoading.value = true;
  selectedRecipes.value = [];
  try {
    const response = await listRecipes(recipeQuery);
    recipes.value = response.data.items;
    recipeTotal.value = response.data.total;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "菜谱加载失败"));
  } finally {
    recipeLoading.value = false;
  }
}
function recipeRowSelectable(row: Recipe) {
  return !row.is_formula_confirmed && row.is_active;
}
function handleRecipeSelectionChange(rows: Recipe[]) {
  selectedRecipes.value = rows;
}
async function confirmSelectedRecipes() {
  if (!selectedRecipes.value.length || batchConfirmingRecipes.value) return;
  try {
    await ElMessageBox.confirm(
      `确定批量确认选中的 ${selectedRecipes.value.length} 个菜谱配方吗？系统将校验配方、物料状态和营养数据完整性。`,
      "批量校准确认",
      {
        confirmButtonClass: "app-button-success",
        type: "warning"
      }
    );
    batchConfirmingRecipes.value = true;
    const response = await batchConfirmRecipes(
      selectedRecipes.value.map(recipe => recipe.id)
    );
    ElMessage.success(response.message || "菜谱配方已批量确认");
    await loadRecipes();
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error, "批量校准失败"));
  } finally {
    batchConfirmingRecipes.value = false;
  }
}

const ingredientLoading = ref(false);
const removingIngredientId = ref<string>();
const ingredients = ref<IngredientProfile[]>([]);
const ingredientTotal = ref(0);
const ingredientQuery = reactive({ page: 1, page_size: 20, keyword: "" });
async function loadIngredients() {
  ingredientLoading.value = true;
  try {
    const response = await listIngredientProfiles(ingredientQuery);
    ingredients.value = response.data.items;
    ingredientTotal.value = response.data.total;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "食材档案加载失败"));
  } finally {
    ingredientLoading.value = false;
  }
}
async function loadOptions() {
  try {
    const response = await getCanteenOptions(activeTab.value);
    Object.assign(options, response.data);
    if (generateVisible.value && !generateForm.warehouse_id) {
      generateForm.warehouse_id = defaultCanteenWarehouseId();
    }
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "基础选项加载失败"));
  }
}
async function refreshArchives() {
  await Promise.all([
    activeTab.value === "recipes" ? loadRecipes() : loadIngredients(),
    loadOptions()
  ]);
}
function onTabChange(name: string | number) {
  if (name === "recipes" && !recipes.value.length) loadRecipes();
  if (name === "ingredients" && !ingredients.value.length) loadIngredients();
}

const generateVisible = ref(false);
const generating = ref(false);
const generateFormRef = ref<FormInstance>();
const importedMenuRows = ref<Record<string, any>[]>([]);
const nextMonday = dayjs().add((8 - dayjs().day()) % 7 || 7, "day");
const generateForm = reactive<any>({
  plan_name: "",
  dateRange: [
    nextMonday.format("YYYY-MM-DD"),
    nextMonday.add(4, "day").format("YYYY-MM-DD")
  ],
  budget_amount: 50000,
  default_student_male_count: 500,
  default_student_female_count: 500,
  default_staff_count: 50,
  include_weekends: false,
  headcounts: [],
  auto_menu_rules: [],
  warehouse_id: "",
  remark: ""
});
const generateRules: FormRules = {
  plan_name: [{ required: true, message: "请填写计划名称", trigger: "blur" }],
  dateRange: [{ required: true, message: "请选择计划日期", trigger: "change" }],
  budget_amount: [
    { required: true, message: "请填写采购预算", trigger: "change" }
  ],
  warehouse_id: [
    { required: true, message: "请选择食堂仓库", trigger: "change" }
  ]
};
function defaultCanteenWarehouseId() {
  const warehouses = options.warehouses.filter(item => item.warehouse_name.trim() === "食堂仓库");
  return warehouses.length === 1 ? warehouses[0].warehouse_id : "";
}
function openGenerate() {
  generationError.value = "";
  importedMenuRows.value = [];
  generateForm.plan_name = `${nextMonday.format("M月D日")}周菜谱`;
  generateForm.warehouse_id = defaultCanteenWarehouseId();
  generateForm.headcounts = [];
  resetAutoMenuRules();
  generateVisible.value = true;
}
function resetAutoMenuRules() {
  generateForm.auto_menu_rules = options.auto_menu_rules.map(rule => ({
    meal_type: rule.meal_type,
    slot_type: rule.slot_type,
    slot_label: rule.slot_label,
    dish_count: rule.dish_count,
    selection_percent: toNumber(rule.default_selection_ratio) * 100
  }));
}
function ratioTotalLabel(row: any) {
  const total = row.dish_count * toNumber(row.selection_percent);
  return `${formatNumber(total, 0)}%（人均${formatNumber(total / 100, 2)}份）`;
}
function buildHeadcounts() {
  const [start, end] = generateForm.dateRange ?? [];
  if (!start || !end) {
    ElMessage.warning("请先选择计划日期");
    return;
  }
  const rows: Record<string, any>[] = [];
  let current = dayjs(start);
  const last = dayjs(end);
  while (!current.isAfter(last, "day")) {
    const isWeekend = [0, 6].includes(current.day());
    if (generateForm.include_weekends || !isWeekend) {
      for (const meal_type of ["breakfast", "lunch", "dinner"]) {
        rows.push({
          date: current.format("YYYY-MM-DD"),
          meal_type,
          student_male_count: generateForm.default_student_male_count,
          student_female_count: generateForm.default_student_female_count,
          staff_count: generateForm.default_staff_count
        });
      }
    }
    current = current.add(1, "day");
  }
  generateForm.headcounts = rows;
}
async function submitGenerate() {
  if (generating.value || planningProgress.value) return;
  if (hasSavedPlanningTask()) {
    ElMessage.warning("正在恢复上次计算任务，请先核对原任务结果");
    await resumePlanningTask();
    return;
  }
  if (!(await generateFormRef.value?.validate().catch(() => false))) return;
  generationError.value = "";
  generating.value = true;
  try {
    const plan = await startAndWaitForTask<PlanDetail>(requestId => startGeneratePlan({
      ...generateForm,
      start_date: generateForm.dateRange[0],
      end_date: generateForm.dateRange[1],
      warehouse_id: generateForm.warehouse_id,
      menu_rows: importedMenuRows.value,
      auto_menu_rules: generateForm.auto_menu_rules.map(rule => ({
        meal_type: rule.meal_type,
        slot_type: rule.slot_type,
        selection_ratio: toNumber(rule.selection_percent) / 100
      }))
    }, requestId), "generate");
    generateVisible.value = false;
    ElMessage.success("周期菜谱已生成");
    await loadPlans();
    await openPlan(plan.id);
  } catch (error) {
    if (!planningAbort.signal.aborted) {
      generationError.value = getHttpErrorMessage(error, "采购计划生成失败，请刷新列表核对后重试");
      ElMessage.error(generationError.value);
    }
  } finally {
    generating.value = false;
  }
}
async function downloadTemplate() {
  try {
    downloadBlob(await downloadMenuTemplate(), "菜谱导入模板.xlsx");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "模板下载失败"));
  }
}
async function handleMenuFile(uploadFile: UploadFile) {
  if (!uploadFile.raw) return;
  try {
    const response = await importMenuPreview(uploadFile.raw);
    if (response.data.failed_count) {
      await ElMessageBox.alert(
        response.data.errors
          .map(item => `第${item.row}行：${item.message}`)
          .join("<br>"),
        "导入文件存在问题",
        { dangerouslyUseHTMLString: true, type: "warning" }
      );
    }
    importedMenuRows.value = response.data.rows;
    if (response.data.rows.length) {
      const dates = response.data.rows.map(item => item.date).sort();
      generateForm.dateRange = [dates[0], dates[dates.length - 1]];
      ElMessage.success(`已读取 ${response.data.row_count} 行菜谱`);
    }
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "菜谱导入失败"));
  }
}

const recipeVisible = ref(false);
const savingRecipe = ref(false);
const recipeForm = reactive<any>({});
function openRecipe(tableRow?: unknown) {
  const row = tableRow as Recipe | undefined;
  Object.assign(recipeForm, {
    id: row?.id,
    recipe_name: row?.recipe_name ?? "",
    meal_type: row?.meal_type ?? "lunch_dinner",
    slot_type: row?.slot_type ?? "secondary_meat",
    target_group: row?.target_group ?? "both",
    cooking_method: row?.cooking_method ?? "食堂常规制作",
    is_formula_confirmed: row?.is_formula_confirmed ?? false,
    is_active: row?.is_active ?? true,
    sort_no: row?.sort_no ?? 0,
    remark: row?.remark ?? "",
    ingredients: (row?.ingredients ?? []).map(line => ({
      item_id: line.item_id,
      net_quantity_g: toNumber(line.net_quantity_g),
      is_seasoning: Boolean(line.is_seasoning),
      sort_no: line.sort_no ?? 0
    }))
  });
  recipeVisible.value = true;
}
function addRecipeIngredient() {
  recipeForm.ingredients.push({
    item_id: "",
    net_quantity_g: 50,
    is_seasoning: false,
    sort_no: recipeForm.ingredients.length + 1
  });
}
function isRecipeItemSelected(itemId: string, currentIndex: number) {
  return recipeForm.ingredients.some(
    (line: any, index: number) =>
      index !== currentIndex && line.item_id === itemId
  );
}
async function submitRecipe() {
  if (
    !recipeForm.recipe_name ||
    !recipeForm.ingredients.length ||
    recipeForm.ingredients.some(line => !line.item_id || !line.net_quantity_g)
  ) {
    ElMessage.warning("请填写菜品名称和完整配方");
    return;
  }
  const itemIds = recipeForm.ingredients.map(line => line.item_id);
  if (new Set(itemIds).size !== itemIds.length) {
    ElMessage.warning("同一种食材不能在配方中重复添加");
    return;
  }
  savingRecipe.value = true;
  try {
    await saveRecipe({ ...recipeForm, id: undefined }, recipeForm.id);
    recipeVisible.value = false;
    ElMessage.success("菜谱已保存");
    await Promise.all([loadRecipes(), loadOptions()]);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "菜谱保存失败"));
  } finally {
    savingRecipe.value = false;
  }
}
async function removeRecipe(tableRow: unknown) {
  const row = tableRow as Recipe;
  try {
    await ElMessageBox.confirm(
      `确定删除菜谱“${row.recipe_name}”吗？`,
      "删除确认",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      }
    );
    await deleteRecipe(row.id);
    ElMessage.success("菜谱已删除");
    await loadRecipes();
  } catch (error) {
    if (error !== "cancel")
      ElMessage.error(getHttpErrorMessage(error, "删除失败"));
  }
}

const ingredientVisible = ref(false);
const ingredientMaterialLocked = ref(false);
const savingIngredient = ref(false);
const ingredientForm = reactive<any>({});
const ingredientPurchaseFields = [
  { key: "edible_rate", label: "可食率", min: 0.00001, max: 1, decimals: 5 },
  { key: "loss_rate", label: "损耗率", min: 0, max: 1, decimals: 5 },
  { key: "purchase_rounding_jin", label: "采购取整（斤）", min: 0.001, decimals: 3 },
  { key: "stock_unit_to_kg", label: "库存单位折算（kg）", min: 0.000001, decimals: 6 },
  { key: "manual_purchase_price", label: "采购价（元/库存单位）", min: 0, decimals: 2 }
];
const ingredientAnalysisVisible = ref(false);
const ingredientAnalysisLoading = ref(false);
const ingredientAnalysisJobs = shallowRef<IngredientAnalysisEntry[]>([]);
const ingredientAnalysisQuery = reactive({ page: 1, page_size: 20 });
const ingredientAnalysisTotal = ref(0);
const ingredientAnalysisPollError = ref(false);
let ingredientAnalysisViewVersion = 0;
let ingredientAnalysisTimer: number | undefined;
let ingredientAnalysisPolling = false;
const ingredientAnalysisReview = ref<IngredientAnalysisJob["result"] | null>(null);
const ingredientSelectedSourceUrl = ref<string | null>(null);
const ingredientAdoptedStatus = ref<HTMLElement[]>([]);
const ingredientCandidateDetailsOpen = ref<string | null>(null);
const ingredientCandidateRows = computed(() =>
  (ingredientAnalysisReview.value?.candidates ?? []).map((candidate, index) => {
    const details = ingredientCandidateDetails(candidate);
    const canApply = candidate.can_apply || Boolean(candidate.can_apply_manually);
    return {
      candidate,
      details,
      canApply,
      isCurrent: canApply && Boolean(candidate.source_url) &&
        candidate.source_url === ingredientAnalysisReview.value?.source_url && ingredientMatchedCount.value > 0,
      key: candidate.source_url || `${candidate.source_description}-${index}`,
      hasDetails: Boolean(details.length || candidate.warnings.length || candidate.nutrient_source || candidate.source_confirmed)
    };
  })
);
function closeIngredientCandidateDetails(key: string) {
  if (ingredientCandidateDetailsOpen.value === key) ingredientCandidateDetailsOpen.value = null;
}
const ingredientSuggestedValues = new Map<string, number>();
let ingredientSuggestedSource: string | undefined;
const ingredientEvidenceJob = ref<IngredientAnalysisJob | null>(null);
const ingredientAnalysisBusy = ref(false);
let ingredientEvidenceViewVersion = 0;
const ingredientSourceEntryOpen = ref(false);
const ingredientSourceEntry = ref("");
const ingredientAnalysisPending = computed(() =>
  ingredientEvidenceJob.value !== null && isActiveIngredientJob(ingredientEvidenceJob.value)
);
const ingredientAnalysisWaitingRetry = computed(() =>
  ingredientEvidenceJob.value !== null && isWaitingIngredientRetry(ingredientEvidenceJob.value)
);
const ingredientAnalysisCanSubmit = computed(() =>
  !ingredientAnalysisBusy.value && (!ingredientAnalysisPending.value || ingredientAnalysisWaitingRetry.value)
);
watch([ingredientVisible, ingredientAnalysisPending, ingredientAnalysisBusy], ([visible, pending, busy], _, onCleanup) => {
  if (!visible || !pending || busy) return;
  const timer = window.setTimeout(() => void refreshIngredientEvidence(true), 4000);
  onCleanup(() => window.clearTimeout(timer));
});
const ingredientMatchedCount = computed(() =>
  nutrientFields.filter(field => ingredientAnalysisReview.value?.nutrients?.[field.key] != null).length
);
type IngredientEvidence = NonNullable<IngredientAnalysisJob["result"]["nutrient_evidence"]>[string];
const ingredientShownEvidence = computed(() =>
  Object.fromEntries(Object.entries(ingredientAnalysisReview.value?.nutrient_evidence ?? {}).filter(
    ([key, evidence]) => evidence.amount != null && ingredientForm[key] === toNumber(evidence.amount)
  ))
);
const ingredientAnalysisSelection = computed(() => {
  const url = ingredientAnalysisReview.value?.source_url;
  const version = ingredientEvidenceJob.value?.analysis_version;
  if (!url || !version || !ingredientSuggestedSource || ingredientForm.nutrient_source !== ingredientSuggestedSource) return null;
  if (!Object.values(ingredientShownEvidence.value).some(evidence => evidence.source_url === url)) return null;
  return { source_url: url, analysis_version: version };
});
function ingredientEvidenceLabel(evidence: IngredientEvidence) {
  return evidence.amount == null ? evidence.source_name : `${evidence.source_name}（${toNumber(evidence.amount)}）`;
}
const ingredientSourceLabel = computed(() => {
  const source = ingredientAnalysisReview.value;
  const chineseName = source?.source_description_zh || source?.source_description || "";
  if (/[\u3400-\u9fff]/.test(chineseName)) return chineseName;
  const fdcId = source?.source_url?.match(/^https:\/\/fdc\.nal\.usda\.gov\/food-details\/(\d+)\/nutrients$/)?.[1];
  return fdcId ? `查看原始条目（编号 ${fdcId}）` : "查看原始条目";
});
const ingredientSourceProvider = computed(() =>
  ingredientAnalysisReview.value?.nutrient_source?.split(" · ")[0]?.replace(/^USDA FoodData Central$/, "美国农业部食物成分数据库")
);
const ingredientAnalysisStates: Record<IngredientAnalysisEntry["status_code"], string> = {
  not_started: "待建档",
  pending: "排队中",
  processing: "分析中",
  review: "待复核",
  failed: "分析失败",
  done: "已建档",
  skipped: "已结束"
};
const ingredientAnalysisStageLabels: Record<NonNullable<IngredientAnalysisJob["stage"]>, string> = {
  searching: "查询营养来源",
  checking: "核对候选条目",
  summarizing: "汇总营养数据"
};
const ingredientAnalysisStageProgress: Record<NonNullable<IngredientAnalysisJob["stage"]>, number> = {
  searching: 25,
  checking: 50,
  summarizing: 75
};

function ingredientJobPhaseProgress(row: IngredientAnalysisJob) {
  if (row.status_code === "pending") return 0;
  if (row.status_code === "processing") return ingredientAnalysisStageProgress[row.stage ?? "searching"];
  return 100;
}

function isActiveIngredientJob(row: IngredientAnalysisEntry): row is IngredientAnalysisJob & {
  status_code: "pending" | "processing";
} {
  return row.status_code === "pending" || row.status_code === "processing";
}
const hasActiveIngredientJobs = computed(() => ingredientAnalysisJobs.value.some(isActiveIngredientJob));

function isWaitingIngredientRetry(row: IngredientAnalysisEntry) {
  return row.status_code === "pending" && Boolean(row.retry_at);
}

function ingredientJobStatus(row: IngredientAnalysisEntry) {
  if (isWaitingIngredientRetry(row)) return "等待重试";
  return ingredientAnalysisStates[row.status_code];
}

function ingredientJobMissing(result: IngredientAnalysisJob["result"]) {
  if (!nutrientFields.some(field => result.nutrients?.[field.key] != null)) return "";
  const missing = nutrientFields.filter(field => result.nutrients?.[field.key] == null);
  return missing.length ? `缺项：${missing.map(field => field.label.slice(0, field.label.lastIndexOf(" "))).join("、")}` : "";
}

function ingredientJobNote(row: IngredientAnalysisEntry) {
  if (row.status_code === "not_started") return "";
  const messages = (row.result.message || "").split("；").filter(text =>
    text && text !== "部分营养值缺失" && (row.status_code !== "failed" || text !== row.result.message)
  );
  return [...new Set([...messages, ...(row.result.search_diagnostics ?? [])])].join("；");
}

function ingredientJobProgress(row: IngredientAnalysisEntry) {
  switch (row.status_code) {
    case "not_started":
      return "未提交 AI 分析";
    case "pending":
      return row.retry_at ? `最早 ${dayjs(row.retry_at).format("M/D HH:mm")} 重试` : "等待后台领取";
    case "processing":
      return row.stage ? ingredientAnalysisStageLabels[row.stage] : "后台正在处理";
    case "review": {
      const count = nutrientFields.filter(field => row.result.nutrients?.[field.key] != null).length;
      if (count) return `已预填 ${count} / ${nutrientFields.length} 项`;
      const options = row.result.candidates?.length;
      return options ? `找到 ${options} 个候选，待核对后采用` : "未找到可核对条目";
    }
    case "done":
      return "已自动生成营养档案";
    case "failed":
      return row.result.message || "后台分析未完成，请重新分析";
    default:
      return row.result.message || "任务已结束";
  }
}

function stopIngredientAnalysisPolling() {
  if (ingredientAnalysisTimer !== undefined) window.clearTimeout(ingredientAnalysisTimer);
  ingredientAnalysisTimer = undefined;
}

function scheduleIngredientAnalysisPoll() {
  if (!ingredientAnalysisVisible.value || ingredientAnalysisLoading.value || ingredientAnalysisPolling
      || ingredientAnalysisTimer !== undefined || !hasActiveIngredientJobs.value) return;
  ingredientAnalysisTimer = window.setTimeout(() => {
    ingredientAnalysisTimer = undefined;
    void pollIngredientAnalysis();
  }, 4000);
}

async function pollIngredientAnalysis() {
  if (!ingredientAnalysisVisible.value || ingredientAnalysisLoading.value || ingredientAnalysisPolling) return;
  const ids = new Set(ingredientAnalysisJobs.value.filter(isActiveIngredientJob).map(row => row.id));
  if (!ids.size) return;
  const viewVersion = ingredientAnalysisViewVersion;
  ingredientAnalysisPolling = true;
  try {
    const { data } = await getIngredientAnalysisProgress([...ids]);
    if (!ingredientAnalysisVisible.value || viewVersion !== ingredientAnalysisViewVersion) return;
    const updates = new Map(data.map(row => [row.id, row]));
    if ([...ids].some(id => !updates.has(id))) {
      await loadIngredientAnalysis();
      return;
    }
    ingredientAnalysisJobs.value = ingredientAnalysisJobs.value.map(row =>
      row.status_code === "not_started" ? row : updates.get(row.id) ?? row
    );
    ingredientAnalysisPollError.value = false;
  } catch {
    if (ingredientAnalysisVisible.value && viewVersion === ingredientAnalysisViewVersion) {
      ingredientAnalysisPollError.value = true;
    }
  } finally {
    ingredientAnalysisPolling = false;
    scheduleIngredientAnalysisPoll();
  }
}

async function loadIngredientAnalysis() {
  stopIngredientAnalysisPolling();
  const viewVersion = ++ingredientAnalysisViewVersion;
  ingredientAnalysisLoading.value = true;
  try {
    const response = await listIngredientAnalysisJobs({ ...ingredientAnalysisQuery });
    if (!ingredientAnalysisVisible.value || viewVersion !== ingredientAnalysisViewVersion) return;
    ingredientAnalysisJobs.value = response.data.items;
    ingredientAnalysisTotal.value = response.data.total;
    ingredientAnalysisPollError.value = false;
  } catch (error) {
    if (viewVersion === ingredientAnalysisViewVersion) ElMessage.error(getHttpErrorMessage(error, "加载建档任务失败"));
  } finally {
    if (viewVersion === ingredientAnalysisViewVersion) {
      ingredientAnalysisLoading.value = false;
      scheduleIngredientAnalysisPoll();
    }
  }
}

function openIngredientAnalysis() {
  ingredientAnalysisVisible.value = true;
  void loadIngredientAnalysis();
}

watch(ingredientAnalysisVisible, visible => {
  if (!visible) {
    ++ingredientAnalysisViewVersion;
    stopIngredientAnalysisPolling();
    ingredientAnalysisLoading.value = false;
    ingredientAnalysisPollError.value = false;
  }
});
onBeforeUnmount(() => {
  ingredientAnalysisVisible.value = false;
  stopIngredientAnalysisPolling();
});

async function viewAnalyzedIngredient(job: IngredientAnalysisJob) {
  ingredientAnalysisVisible.value = false;
  ingredientQuery.keyword = job.item_no;
  ingredientQuery.page = 1;
  await loadIngredients();
  const profile = ingredients.value.find(row => row.item_id === job.item_id);
  if (profile && hasPerms("canteen_ingredient:update")) await openIngredient(profile);
}

async function openIngredientForAnalysis(row: IngredientAnalysisEntry) {
  ingredientAnalysisVisible.value = false;
  await openIngredient(undefined, row);
}

function applyIngredientEvidence(job: IngredientAnalysisJob, applyDefaults = false) {
  if (ingredientEvidenceJob.value && ingredientEvidenceJob.value.analysis_version !== job.analysis_version) {
    clearSuggestedIngredientValues();
    ingredientSelectedSourceUrl.value = null;
  }
  ingredientEvidenceJob.value = job;
  applyIngredientResult(job.result, applyDefaults);
}

function applyIngredientResult(result: IngredientAnalysisJob["result"], applyDefaults = false) {
  ingredientAnalysisReview.value = result;
  if (!ingredientCandidateRows.value.length) ingredientCandidateDetailsOpen.value = null;
  if (applyDefaults && result.food_category) ingredientForm.food_category = result.food_category;
  const willFillNutrient = nutrientFields.some(field => result.nutrients?.[field.key] != null && ingredientForm[field.key] == null);
  if (result.nutrient_source && (applyDefaults || (!ingredientForm.nutrient_source && (!ingredientForm.id || willFillNutrient)))) {
    ingredientForm.nutrient_source = result.nutrient_source.replace(
      /^USDA FoodData Central · FDC (?=\d)/,
      "美国农业部食物成分数据库 · 编号 "
    );
    ingredientSuggestedSource = ingredientForm.nutrient_source;
  }
  if (applyDefaults && result.stock_unit_to_kg != null) ingredientForm.stock_unit_to_kg = toNumber(result.stock_unit_to_kg);
  if (applyDefaults && result.edible_rate != null) ingredientForm.edible_rate = toNumber(result.edible_rate);
  for (const field of nutrientFields) {
    const value = result.nutrients?.[field.key];
    if (value != null && ingredientForm[field.key] == null) {
      const amount = toNumber(value);
      ingredientForm[field.key] = amount;
      ingredientSuggestedValues.set(field.key, amount);
    }
  }
}

async function applyIngredientCandidate(candidate: IngredientAnalysisCandidate) {
  const review = ingredientAnalysisReview.value;
  if (!review || (!candidate.can_apply && !candidate.can_apply_manually)) return;
  if (!candidate.can_apply) {
    const name = candidate.source_description_zh || candidate.source_description;
    try {
      await ElMessageBox.confirm(
        `请核对「${name}」是否适用于「${ingredientForm.item_name}」，包括品种、部位、品牌、规格和加工状态。确认后将数据填入当前表单。`,
        "手动采用营养来源",
        { type: "warning", confirmButtonText: "采用", cancelButtonText: "取消" }
      );
    } catch {
      return;
    }
    if (!ingredientVisible.value || ingredientAnalysisReview.value !== review) return;
  }
  clearSuggestedIngredientValues();
  ingredientSelectedSourceUrl.value = candidate.source_url ?? null;
  applyIngredientResult({
    candidates: review.candidates,
    nutrient_source: candidate.nutrient_source,
    source_url: candidate.source_url,
    source_description: candidate.source_description,
    source_description_zh: candidate.source_description_zh,
    source_confirmed: candidate.source_confirmed,
    nutrients: candidate.nutrients,
    nutrient_evidence: candidate.nutrient_evidence,
    nutrient_issues: candidate.nutrient_issues,
    search_diagnostics: review.search_diagnostics
  });
  await nextTick();
  ingredientAdoptedStatus.value[0]?.focus({ preventScroll: true });
}

function clearSuggestedIngredientValues() {
  for (const [key, amount] of ingredientSuggestedValues) {
    if (ingredientForm[key] === amount) ingredientForm[key] = null;
  }
  ingredientSuggestedValues.clear();
  if (ingredientForm.nutrient_source === ingredientSuggestedSource) ingredientForm.nutrient_source = "";
  ingredientSuggestedSource = undefined;
}

async function refreshIngredientEvidence(quiet = false) {
  if (ingredientAnalysisBusy.value) return;
  const { item_id, id } = ingredientForm;
  const viewVersion = ingredientEvidenceViewVersion;
  ingredientAnalysisBusy.value = true;
  try {
    const { data } = await getIngredientAnalysis(item_id, id);
    if (ingredientVisible.value && viewVersion === ingredientEvidenceViewVersion) {
      if (data) applyIngredientEvidence(data);
      else ingredientEvidenceJob.value = null;
    }
  } catch (error) {
    if (!quiet && ingredientVisible.value && viewVersion === ingredientEvidenceViewVersion) {
      ElMessage.error(getHttpErrorMessage(error, "加载营养分析结果失败"));
    }
  } finally {
    if (viewVersion === ingredientEvidenceViewVersion) ingredientAnalysisBusy.value = false;
  }
}

async function requestIngredientEvidence(withSource: boolean) {
  if (!ingredientAnalysisCanSubmit.value) return;
  const { item_id, id } = ingredientForm;
  const viewVersion = ingredientEvidenceViewVersion;
  const input = withSource ? ingredientSourceEntry.value.trim() : "";
  const payload = !input ? { review_all: Boolean(id) } : /^https?:\/\//i.test(input) ? { source_url: input } : { label_text: input };
  ingredientAnalysisBusy.value = true;
  try {
    const { data } = await submitIngredientAnalysis(item_id, id, payload);
    if (ingredientVisible.value && viewVersion === ingredientEvidenceViewVersion) {
      applyIngredientEvidence(data);
      if (withSource) {
        ingredientSourceEntry.value = "";
        ingredientSourceEntryOpen.value = false;
      }
      ElMessage.success(data.status_code === "review" ? "来源已提取，请核对后保存" : "已提交后台分析");
    }
  } catch (error) {
    if (ingredientVisible.value && viewVersion === ingredientEvidenceViewVersion) {
      ElMessage.error(getHttpErrorMessage(error, "提交营养分析失败"));
    }
  } finally {
    if (viewVersion === ingredientEvidenceViewVersion) ingredientAnalysisBusy.value = false;
  }
}

function clearIngredientEvidence() {
  ingredientEvidenceViewVersion++;
  ingredientAnalysisReview.value = null;
  ingredientSelectedSourceUrl.value = null;
  ingredientCandidateDetailsOpen.value = null;
  ingredientEvidenceJob.value = null;
  ingredientAnalysisBusy.value = false;
  ingredientSourceEntryOpen.value = false;
  ingredientSourceEntry.value = "";
  ingredientSuggestedValues.clear();
  ingredientSuggestedSource = undefined;
}

async function openIngredient(tableRow?: unknown, analysisEntry?: IngredientAnalysisEntry) {
  clearIngredientEvidence();
  const row = tableRow as IngredientProfile | undefined;
  if (!row) {
    options.material_items = [];
    await loadOptions();
  }
  Object.assign(
    ingredientForm,
    row
      ? JSON.parse(JSON.stringify(row))
      : {
          id: undefined,
          item_id: "",
          item_no: "",
          item_name: "",
          food_category: "蔬菜",
          edible_rate: 1,
          loss_rate: 0,
          purchase_rounding_jin: 1,
          stock_unit_to_kg: null,
          manual_purchase_price: null,
          nutrient_source: "",
          is_active: true,
          remark: ""
        }
  );
  if (row) {
    for (const key of [
      "edible_rate",
      "loss_rate",
      "purchase_rounding_jin",
      "stock_unit_to_kg",
      "manual_purchase_price",
      ...nutrientFields.map(item => item.key)
    ]) {
      const value = row[key];
      ingredientForm[key] =
        value === null || value === undefined ? null : toNumber(value);
    }
  } else {
    for (const field of nutrientFields) ingredientForm[field.key] = null;
  }
  ingredientMaterialLocked.value = Boolean(analysisEntry);
  if (analysisEntry) {
    ingredientForm.item_id = analysisEntry.item_id;
    onIngredientItemChange(analysisEntry.item_id, analysisEntry);
    if (analysisEntry.status_code !== "not_started") applyIngredientEvidence(analysisEntry, true);
  }
  ingredientVisible.value = true;
  if (row) void refreshIngredientEvidence();
}
function onIngredientItemChange(itemId: string, fallback?: CanteenOptions["material_items"][number]) {
  clearIngredientEvidence();
  const item = options.material_items.find(value => value.item_id === itemId) ?? fallback;
  ingredientForm.item_name = item?.item_name ?? "";
  ingredientForm.item_no = item?.item_no ?? "";
  ingredientForm.stock_unit_to_kg = item?.stock_unit_to_kg == null ? null : toNumber(item.stock_unit_to_kg);
  if (item?.unit_price !== null && item?.unit_price !== undefined) {
    ingredientForm.manual_purchase_price = toNumber(item.unit_price);
  }
}
function setIngredientNumber(key: string, value: number | null | undefined, decimals: number) {
  ingredientSuggestedValues.delete(key);
  ingredientForm[key] = normalizeDecimalInput(value, decimals);
}
async function submitIngredient() {
  if (savingIngredient.value) return;
  if (!ingredientForm.item_id) {
    ElMessage.warning("请选择关联物料");
    return;
  }
  savingIngredient.value = true;
  try {
    const allowed = [
      "item_id",
      "food_category",
      "edible_rate",
      "loss_rate",
      "purchase_rounding_jin",
      "stock_unit_to_kg",
      "manual_purchase_price",
      "nutrient_source",
      "is_active",
      "remark",
      ...nutrientFields.map(item => item.key)
    ];
    const payload = Object.fromEntries(
      allowed.map(key => [key, ingredientForm[key]])
    );
    if (ingredientForm.id && ingredientForm.updated_at) payload.expected_updated_at = ingredientForm.updated_at;
    if (ingredientAnalysisSelection.value) payload.analysis_selection = ingredientAnalysisSelection.value;
    await saveIngredientProfile(payload, ingredientForm.id);
    ingredientVisible.value = false;
    ElMessage.success("食材档案已保存");
    await Promise.all([loadIngredients(), loadOptions()]);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "食材档案保存失败"));
  } finally {
    savingIngredient.value = false;
  }
}

async function removeIngredient(tableRow: unknown) {
  const row = tableRow as IngredientProfile;
  if (removingIngredientId.value) return;
  removingIngredientId.value = row.id;
  try {
    await ElMessageBox.confirm(
      `确定删除「${row.item_name}」的营养档案吗？关联物料会保留。`,
      "删除食材营养档案",
      { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消", confirmButtonClass: "app-button-danger" }
    );
    await deleteIngredientProfile(row.id);
    ElMessage.success("食材营养档案已删除");
    await Promise.all([loadIngredients(), loadOptions()]);
    const lastPage = Math.max(1, Math.ceil(ingredientTotal.value / ingredientQuery.page_size));
    if (ingredientQuery.page > lastPage) {
      ingredientQuery.page = lastPage;
      await loadIngredients();
    }
  } catch (error) {
    if (error !== "cancel" && error !== "close") {
      ElMessage.error(getHttpErrorMessage(error, "食材营养档案删除失败"));
    }
  } finally {
    removingIngredientId.value = undefined;
  }
}

const planVisible = ref(false);
const detailLoading = ref(false);
const detailTab = ref("menu");
const currentPlan = ref<PlanDetail>();
const savedPackagePrices = new WeakMap<ProcurementLine, number>();
watch(currentPlan, plan => {
  for (const line of plan?.procurement_snapshot ?? []) {
    if (line.is_whole_package_purchase) {
      savedPackagePrices.set(line, toNumber(line.unit_price_per_kg));
    }
  }
}, { flush: "sync" });
const dailyGenerateVisible = ref(false);
const dailyInitialDate = ref<string>();
const canGenerateDaily = computed(() => Boolean(currentPlan.value && !currentPlan.value.source_plan_id && currentPlan.value.status_code === 'confirmed' && currentPlan.value.nutrition_snapshot.overall_passed && !currentPlan.value.inbound_order_ids?.length && hasPerms('canteen_plan:create') && hasPerms('canteen_plan:detail')));
const isDailyMenuPlan = computed(() => Boolean(currentPlan.value && !currentPlan.value.source_plan_id && (currentPlan.value.generation_config?.procurement_mode === 'daily' || currentPlan.value.daily_plans?.some(row => row.status_code !== 'cancelled'))));
const canEditPurchase = computed(() => Boolean(currentPlan.value && !isDailyMenuPlan.value && !['completed', 'cancelled'].includes(currentPlan.value.status_code) && hasPerms('canteen_plan:update')));
function openDailyGenerate(date?: string) {
  dailyInitialDate.value = date;
  dailyGenerateVisible.value = true;
}
async function onDailyGenerated(plan: PlanDetail) {
  currentPlan.value = plan;
  detailTab.value = 'purchase';
  selectedPurchaseLines.value = [];
  await loadPlans();
}
const nutritionOptimizeVisible = ref(false);
const nutritionOptimizingTarget = ref<string>();
const nutritionOptimizeApplying = ref(false);
const nutritionOptimizePreview = ref<NutritionOptimizeResult>();
const nutritionOptimizeDates = ref<string[]>([]);
const menuAdjustVisible = ref(false);
const menuAdjustSaving = ref(false);
const adjustedDay = ref<any>();
const adjustedNutritionRow = ref<any>();
const savingPurchase = ref(false);
const creatingInbound = ref(false);
const selectedPurchaseLines = ref<PlanDetail["procurement_snapshot"]>([]);
const canCreateInbound = computed(
  () =>
    hasPerms("canteen_plan:create_inbound") &&
    hasPerms("inventory_inbound:create")
);

type MenuSnapshotDay = {
  date: string;
  weekday: number;
  meals: Array<{
    meal_type: string;
    dishes: Array<{
      recipe_name: string;
      slot_type: string;
      audience?: string;
    }>;
  }>;
};

type WeeklyMenuRow = {
  key: string;
  dishes: string[];
  categoryLabel: string;
  slotRowIndex: number;
  slotRowCount: number;
};

const WEEKLY_MENU_PAGE_SIZE = 5;
const mealSlotOrder: Record<string, string[]> = {
  breakfast: ["breakfast"],
  lunch: ["staple", "big_meat", "secondary_meat", "vegetable", "soup"],
  dinner: ["staple", "big_meat", "secondary_meat", "vegetable", "soup"]
};

function menuDishLabel(dish: { recipe_name: string; audience?: string; portion_factor?: number | string }) {
  const portion = toNumber(dish.portion_factor ?? 1);
  const amount = portion === 1 ? "" : `（每份用量${formatNumber(portion * 100, 0)}%）`;
  if (!dish.audience || dish.audience === "both") return dish.recipe_name + amount;
  return `${dish.recipe_name}（${audienceLabel(dish.audience)}）${amount}`;
}

function buildWeeklyMealRows(days: MenuSnapshotDay[], mealType: string) {
  const rows: WeeklyMenuRow[] = [];
  for (const slotType of mealSlotOrder[mealType]) {
    const dailyDishes = days.map(day => {
      const meal = day.meals.find(item => item.meal_type === mealType);
      return (meal?.dishes ?? [])
        .filter(dish => dish.slot_type === slotType)
        .map(menuDishLabel);
    });
    const slotRowCount = Math.max(1, ...dailyDishes.map(items => items.length));
    for (let slotRowIndex = 0; slotRowIndex < slotRowCount; slotRowIndex += 1) {
      rows.push({
        key: `${mealType}-${slotType}-${slotRowIndex}`,
        dishes: dailyDishes.map(items => items[slotRowIndex] ?? ""),
        categoryLabel: slotType === "breakfast" ? "任选" : slotLabel(slotType),
        slotRowIndex,
        slotRowCount
      });
    }
  }
  return rows;
}

const weeklyMenuPages = computed(() => {
  const days = (currentPlan.value?.menu_snapshot ?? []) as MenuSnapshotDay[];
  const pages = [];
  for (let index = 0; index < days.length; index += WEEKLY_MENU_PAGE_SIZE) {
    const pageDays = days.slice(index, index + WEEKLY_MENU_PAGE_SIZE);
    const meals = ["breakfast", "lunch", "dinner"]
      .filter(mealType =>
        pageDays.some(day =>
          day.meals.some(meal => meal.meal_type === mealType)
        )
      )
      .map(mealType => ({
        mealType,
        label: mealLabel(mealType),
        rows: buildWeeklyMealRows(pageDays, mealType)
      }));
    pages.push({ days: pageDays, meals });
  }
  return pages;
});

const weeklyMenuTitle = computed(() => {
  const planName = currentPlan.value?.plan_name?.trim() || "每日菜谱";
  return planName.replace(/菜谱采购计划/g, "菜谱").replace(/采购计划/g, "菜谱");
});

function chineseCount(value: number) {
  return (
    ["零", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十"][value] ??
    String(value)
  );
}

const weeklyMenuRuleSummary = computed(() => {
  const storedRules =
    currentPlan.value?.generation_config?.auto_menu_rules ?? [];
  const rules = (
    storedRules.length ? storedRules : options.auto_menu_rules
  ).filter(
    (rule: any) =>
      rule.meal_type === "lunch" &&
      ["big_meat", "secondary_meat", "vegetable", "soup"].includes(
        rule.slot_type
      )
  );
  if (!rules.length) return "大荤二选一　　二荤四选一　　小菜二选一　　营养汤";
  return rules
    .map((rule: any) => {
      const defaultRule = options.auto_menu_rules.find(
        item =>
          item.meal_type === rule.meal_type && item.slot_type === rule.slot_type
      );
      const count = toNumber(rule.dish_count ?? defaultRule?.dish_count);
      const ratio = toNumber(
        rule.selection_ratio ??
          rule.default_selection_ratio ??
          defaultRule?.default_selection_ratio
      );
      const selected = Math.round(count * ratio);
      const label = slotLabel(rule.slot_type);
      if (rule.slot_type === "soup" && count === 1 && selected === 1)
        return label;
      return `${label}${chineseCount(count)}选${chineseCount(selected)}`;
    })
    .join("　　");
});

const weeklyMenuFooter = computed(
  () =>
    currentPlan.value?.remark?.trim()
);

function formatMenuDate(value: string) {
  return dayjs(value).format("M月D日");
}

async function previewNutritionOptimization(date?: string) {
  if (!currentPlan.value || nutritionOptimizingTarget.value || planningProgress.value || generating.value) return;
  if (hasSavedPlanningTask()) {
    ElMessage.warning("正在恢复上次计算任务，请先核对原任务结果");
    await resumePlanningTask();
    return;
  }
  const planId = currentPlan.value.id;
  nutritionOptimizingTarget.value = date ?? "all";
  nutritionOptimizeDates.value = date ? [date] : [];
  try {
    nutritionOptimizePreview.value = undefined;
    const dates = [...nutritionOptimizeDates.value];
    const preview = await startAndWaitForTask<NutritionOptimizeResult>(requestId => startNutritionOptimization(planId, dates, requestId), "optimize", planId, dates);
    if (currentPlan.value?.id !== planId) {
      ElMessage.info("原计划的优化预览已完成，请打开该计划后重新查看");
      return;
    }
    nutritionOptimizePreview.value = preview;
    nutritionOptimizeVisible.value = true;
  } catch (error) {
    if (!planningAbort.signal.aborted) ElMessage.error(getHttpErrorMessage(error, "营养智能优化失败"));
  } finally {
    nutritionOptimizingTarget.value = undefined;
  }
}

async function applyNutritionOptimization() {
  if (
    !currentPlan.value ||
    !nutritionOptimizePreview.value?.can_apply ||
    nutritionOptimizeApplying.value
  )
    return;
  nutritionOptimizeApplying.value = true;
  try {
    const response = await optimizePlanNutrition(
      currentPlan.value.id,
      nutritionOptimizeDates.value,
      true,
      nutritionOptimizePreview.value.preview_token
    );
    if (response.data.plan) currentPlan.value = response.data.plan;
    nutritionOptimizeVisible.value = false;
    nutritionOptimizePreview.value = undefined;
    ElMessage.success(response.message || "营养优化已应用");
    await loadPlans();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "营养优化应用失败"));
  } finally {
    nutritionOptimizeApplying.value = false;
  }
}

function recipeCandidates(mealType: string, dish: any) {
  return options.recipe_options.filter(recipe => {
    const mealMatches =
      recipe.meal_type === mealType ||
      recipe.meal_type === "all" ||
      (["lunch", "dinner"].includes(mealType) &&
        recipe.meal_type === "lunch_dinner");
    const audienceMatches =
      recipe.target_group === "both" ||
      (dish.audience !== "both" && recipe.target_group === dish.audience);
    return (
      mealMatches && recipe.slot_type === dish.slot_type && audienceMatches
    );
  });
}

function selectedRecipeNutrition(recipeId: string) {
  return (
    options.recipe_options.find(recipe => recipe.id === recipeId)
      ?.nutrition_per_serving ?? {}
  );
}

function onAdjustedRecipeChange(dish: any) {
  const recipe = options.recipe_options.find(
    item => item.id === dish.recipe_id
  );
  if (!recipe) return;
  dish.recipe_name = recipe.recipe_name;
  dish.nutrition_per_serving = recipe.nutrition_per_serving;
}

function currentMenuRules(mealType: string) {
  const stored = currentPlan.value?.generation_config?.auto_menu_rules ?? [];
  const source = stored.length ? stored : options.auto_menu_rules;
  return source.filter((rule: any) => rule.meal_type === mealType);
}

function mealRatioChecks(meal: any) {
  const audiences: string[] = [];
  if (
    toNumber(meal.student_male_count) + toNumber(meal.student_female_count) >
    0
  )
    audiences.push("student");
  if (toNumber(meal.staff_count) > 0) audiences.push("staff");
  return currentMenuRules(meal.meal_type).flatMap((rule: any) =>
    audiences.map(audience => {
      const ratio = toNumber(
        rule.selection_ratio ?? rule.default_selection_ratio
      );
      return {
        key: `${rule.slot_type}-${audience}`,
        slot_type: rule.slot_type,
        audience,
        expected: toNumber(rule.dish_count) * ratio * 100,
        actual: meal.dishes
          .filter(
            (dish: any) =>
              dish.slot_type === rule.slot_type &&
              [audience, "both"].includes(dish.audience)
          )
          .reduce(
            (sum: number, dish: any) => sum + toNumber(dish.selection_percent),
            0
          )
      };
    })
  );
}

function openMenuAdjust(nutritionRow: any) {
  if (!currentPlan.value) return;
  const source = currentPlan.value.menu_snapshot.find(
    day => day.date === nutritionRow.date
  );
  if (!source) {
    ElMessage.error("未找到该日期的菜谱快照");
    return;
  }
  adjustedDay.value = JSON.parse(JSON.stringify(source));
  for (const meal of adjustedDay.value.meals) {
    for (const dish of meal.dishes) {
      dish.selection_percent = toNumber(dish.selection_ratio) * 100;
      dish.portion_factor = toNumber(dish.portion_factor ?? 1);
    }
  }
  adjustedNutritionRow.value = nutritionRow;
  menuAdjustVisible.value = true;
}

function validateAdjustedDay() {
  if (!adjustedDay.value) return false;
  const duplicateKeys = new Set<string>();
  for (const meal of adjustedDay.value.meals) {
    for (const dish of meal.dishes) {
      if (!dish.recipe_id || toNumber(dish.selection_percent) <= 0) {
        ElMessage.warning(
          `${mealLabel(meal.meal_type)}存在未填写完整的菜谱或选择比例`
        );
        return false;
      }
      if (
        !recipeCandidates(meal.meal_type, dish).some(
          item => item.id === dish.recipe_id
        )
      ) {
        ElMessage.warning(
          `菜谱“${dish.recipe_name}”与餐次、类别或适用人群不匹配`
        );
        return false;
      }
      const key = [
        meal.meal_type,
        dish.audience,
        dish.slot_type,
        dish.recipe_id
      ].join("|");
      if (duplicateKeys.has(key)) {
        ElMessage.warning(`${mealLabel(meal.meal_type)}的同类菜品不能重复选择`);
        return false;
      }
      duplicateKeys.add(key);
    }
    const invalidRatio = mealRatioChecks(meal).find(
      item => Math.abs(item.actual - item.expected) > 0.01
    );
    if (invalidRatio) {
      ElMessage.warning(
        `${mealLabel(meal.meal_type)}${slotLabel(invalidRatio.slot_type)}（${audienceLabel(
          invalidRatio.audience
        )}）选择比例合计应为 ${formatNumber(invalidRatio.expected, 2)}%`
      );
      return false;
    }
  }
  return true;
}

async function saveMenuAdjust() {
  if (!currentPlan.value || !adjustedDay.value || !validateAdjustedDay())
    return;
  try {
    await ElMessageBox.confirm(
      "保存将重新计算采购明细、预算和营养分析，采购页中手工调整的计划买量、实际买量和单价会被重置。是否继续？",
      "重新计算确认",
      {
        confirmButtonClass: "app-button-warning",
        type: "warning"
      }
    );
    menuAdjustSaving.value = true;
    const menu = currentPlan.value.menu_snapshot.map(day =>
      day.date === adjustedDay.value.date ? adjustedDay.value : day
    );
    const rows = menu.flatMap(day =>
      day.meals.flatMap(meal =>
        meal.dishes.map(dish => ({
          date: day.date,
          meal_type: meal.meal_type,
          audience: dish.audience,
          slot_type: dish.slot_type,
          recipe_id: dish.recipe_id,
          portion_factor: toNumber(dish.portion_factor ?? 1),
          selection_ratio:
            day.date === adjustedDay.value.date
              ? toNumber(dish.selection_percent) / 100
              : toNumber(dish.selection_ratio)
        }))
      )
    );
    currentPlan.value = (await updatePlanMenu(currentPlan.value.id, rows)).data;
    menuAdjustVisible.value = false;
    adjustedDay.value = undefined;
    adjustedNutritionRow.value = undefined;
    ElMessage.success("菜谱、采购计划和营养分析已重新计算");
    await loadPlans();
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error, "菜谱调整失败"));
  } finally {
    menuAdjustSaving.value = false;
  }
}

async function openPlan(
  id: string,
  targetTab?: "daily" | "menu" | "purchase" | "nutrition"
) {
  planVisible.value = true;
  detailLoading.value = true;
  selectedPurchaseLines.value = [];
  try {
    const plan = (await getPlan(id)).data;
    const selectedTab =
      targetTab ??
      (currentPlan.value?.id === plan.id
        ? detailTab.value
        : plan.source_plan_id
          ? "purchase"
          : "menu");
    // 计划和页签一起切换，避免日采购继承仅存在于周期菜谱的 daily 页签。
    detailTab.value =
      selectedTab === "daily" && plan.source_plan_id ? "purchase" : selectedTab;
    currentPlan.value = plan;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "计划详情加载失败"));
  } finally {
    detailLoading.value = false;
  }
}
function purchaseRowSelectable() {
  return canEditPurchase.value;
}
function handlePurchaseSelectionChange(
  rows: PlanDetail["procurement_snapshot"]
) {
  selectedPurchaseLines.value = rows;
}
async function fillSelectedActualPurchase() {
  if (!selectedPurchaseLines.value.length) {
    ElMessage.warning("请先选择需要填充的食材");
    return;
  }
  const hasExistingValue = selectedPurchaseLines.value.some(
    line =>
      line.actual_purchase_jin !== null &&
      line.actual_purchase_jin !== undefined
  );
  if (hasExistingValue) {
    try {
      await ElMessageBox.confirm(
        "选中项中已有实际买量，继续将按计划买量覆盖这些值。",
        "覆盖确认",
        {
          confirmButtonClass: "app-button-warning",
          type: "warning"
        }
      );
    } catch (error) {
      if (error === "cancel" || error === "close") return;
      throw error;
    }
  }
  for (const line of selectedPurchaseLines.value) {
    line.actual_purchase_jin = line.planned_purchase_jin;
  }
  ElMessage.success(
    `已填充 ${selectedPurchaseLines.value.length} 项，请核对后保存`
  );
}
async function setPlanStatus(tableRow: unknown, target: PlanStatusTransition) {
  const row = tableRow as PlanSummary;
  try {
    await ElMessageBox.confirm(
      `确定将计划“${row.plan_name}”变更为${statusLabel(target)}吗？`,
      "状态确认",
      {
        confirmButtonClass:
          target === "confirmed" ? "app-button-success" : "app-button-warning",
        type: "warning"
      }
    );
    await changePlanStatus(row.id, target);
    ElMessage.success("计划状态已更新");
    await loadPlans();
  } catch (error) {
    if (error !== "cancel")
      ElMessage.error(getHttpErrorMessage(error, "状态更新失败"));
  }
}
async function setCurrentPlanStatus(target: PlanStatusTransition) {
  if (!currentPlan.value) return;
  try {
    await ElMessageBox.confirm(
      `确定${target === "confirmed" ? "确认" : "撤回"}当前计划吗？`,
      "状态确认",
      {
        confirmButtonClass:
          target === "confirmed" ? "app-button-success" : "app-button-warning",
        type: "warning"
      }
    );
    currentPlan.value = (
      await changePlanStatus(currentPlan.value.id, target)
    ).data;
    ElMessage.success("计划状态已更新");
    await loadPlans();
  } catch (error) {
    if (error !== "cancel")
      ElMessage.error(getHttpErrorMessage(error, "状态更新失败"));
  }
}
async function cancelExecutingPlan(tableRow: unknown) {
  const row = tableRow as PlanSummary;
  try {
    await ElMessageBox.confirm(
      `确定取消采购中的计划“${row.plan_name}”吗？取消前必须先作废其未完成的采购入库单。`,
      "取消计划确认",
      {
        confirmButtonClass: "app-button-warning",
        type: "warning"
      }
    );
    await cancelPlan(row.id);
    ElMessage.success("采购计划已取消");
    await loadPlans();
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error, "取消计划失败"));
  }
}
async function cancelCurrentPlan() {
  if (!currentPlan.value) return;
  try {
    await ElMessageBox.confirm(
      "确定取消当前采购计划吗？取消前必须先作废其未完成的采购入库单。",
      "取消计划确认",
      {
        confirmButtonClass: "app-button-warning",
        type: "warning"
      }
    );
    currentPlan.value = (await cancelPlan(currentPlan.value.id)).data;
    ElMessage.success("采购计划已取消");
    await loadPlans();
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error, "取消计划失败"));
  }
}
async function removePlan(tableRow: unknown) {
  const row = tableRow as PlanSummary;
  try {
    await ElMessageBox.confirm(
      `确定删除草稿计划“${row.plan_name}”吗？`,
      "删除确认",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      }
    );
    await deletePlan(row.id);
    ElMessage.success("计划已删除");
    if (row.source_plan_id && currentPlan.value?.id === row.source_plan_id) {
      await openPlan(row.source_plan_id);
    }
    await loadPlans();
  } catch (error) {
    if (error !== "cancel")
      ElMessage.error(getHttpErrorMessage(error, "删除失败"));
  }
}
async function saveProcurement() {
  if (!currentPlan.value) return;
  savingPurchase.value = true;
  try {
    const lines = currentPlan.value.procurement_snapshot.map(line => ({
      item_id: line.item_id,
      planned_purchase_jin: line.planned_purchase_jin,
      actual_purchase_jin: line.actual_purchase_jin,
      unit_price_per_kg: line.unit_price_per_kg,
      supplier_id: line.supplier_id,
      remark: line.remark
    }));
    currentPlan.value = (
      await updatePlanProcurement(currentPlan.value.id, lines)
    ).data;
    selectedPurchaseLines.value = [];
    ElMessage.success("买量和价格已保存");
    await loadPlans();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "采购明细保存失败"));
  } finally {
    savingPurchase.value = false;
  }
}
async function handleCreateInbound() {
  if (!currentPlan.value || creatingInbound.value) return;
  creatingInbound.value = true;
  try {
    await ElMessageBox.confirm(
      "系统将按实际买量（未填写时按计划买量）生成采购入库草稿，确认入库单后才增加库存。",
      "生成入库单",
      { type: "warning" }
    );
    const response = await createPlanInbound(currentPlan.value.id, {
      use_actual_purchase: true
    });
    ElMessage.success(`入库草稿 ${response.data.order_no} 已生成`);
    await openPlan(currentPlan.value.id);
    await loadPlans();
  } catch (error) {
    if (error !== "cancel")
      ElMessage.error(getHttpErrorMessage(error, "入库单生成失败"));
  } finally {
    creatingInbound.value = false;
  }
}
async function printTab(target: "menu" | "purchase" | "nutrition") {
  detailTab.value = target;
  await nextTick();

  await new Promise<void>(resolve => {
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  });

  const targetIds = {
    menu: "print-daily-menu",
    purchase: "print-purchase-plan",
    nutrition: "print-nutrition-analysis"
  } as const;
  const source = document.getElementById(targetIds[target]);
  if (!source) {
    ElMessage.error("未找到可打印内容，请刷新页面后重试");
    return;
  }

  const previousFrame = document.getElementById("canteen-tab-print-frame");
  previousFrame?.remove();

  const orientation = target === "menu" ? "portrait" : "landscape";
  const printFrame = document.createElement("iframe");
  printFrame.id = "canteen-tab-print-frame";
  printFrame.title = "菜谱采购计划打印";
  printFrame.setAttribute("aria-hidden", "true");
  Object.assign(printFrame.style, {
    position: "fixed",
    left: "-12000px",
    top: "0",
    width: target === "menu" ? "794px" : "1123px",
    height: target === "menu" ? "1123px" : "794px",
    border: "0",
    zIndex: "-1",
    pointerEvents: "none"
  });
  document.body.appendChild(printFrame);

  const printDocument = printFrame.contentDocument;
  const printWindow = printFrame.contentWindow;
  if (!printDocument || !printWindow) {
    printFrame.remove();
    ElMessage.error("打印窗口创建失败，请重试");
    return;
  }

  const printRoot = source.cloneNode(true) as HTMLElement;
  printRoot.querySelectorAll(".screen-only, .no-print").forEach(node => {
    node.remove();
  });
  printRoot.classList.add("active-print-area");
  const stylesheetMarkup = Array.from(
    document.querySelectorAll('style, link[rel="stylesheet"]')
  )
    .map(node => {
      if (node instanceof HTMLLinkElement)
        return `<link rel="stylesheet" href="${node.href}">`;
      return node.outerHTML;
    })
    .join("\n");
  const printOverrides = `
    <style>
      @page { size: A4 ${orientation}; margin: 8mm; }
      html, body { margin: 0; padding: 0; background: #fff; }
      body.tab-print-document * { visibility: visible !important; }
      .active-print-area {
        position: static !important;
        inset: auto !important;
        width: 100% !important;
      }
      #print-purchase-plan,
      #print-nutrition-analysis { page: auto !important; }
    </style>
  `;

  await new Promise<void>(resolve => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timeoutId);
      resolve();
    };
    const timeoutId = window.setTimeout(finish, 2000);
    printFrame.addEventListener("load", finish, { once: true });
    printDocument.open();
    printDocument.write(`<!doctype html>
      <html lang="zh-CN">
        <head>
          <meta charset="UTF-8">
          <base href="${document.baseURI}">
          <title>菜谱采购计划打印</title>
          ${stylesheetMarkup}
          ${printOverrides}
        </head>
        <body class="tab-print-document">${printRoot.outerHTML}</body>
      </html>`);
    printDocument.close();
  });

  await printDocument.fonts?.ready;
  await new Promise<void>(resolve => {
    printWindow.requestAnimationFrame(() =>
      printWindow.requestAnimationFrame(() => resolve())
    );
  });

  let cleanupTimer = 0;
  const cleanup = () => {
    window.clearTimeout(cleanupTimer);
    printFrame.remove();
  };
  printWindow.addEventListener("afterprint", cleanup, { once: true });
  cleanupTimer = window.setTimeout(cleanup, 120_000);
  try {
    printWindow.focus();
    printWindow.print();
  } catch {
    cleanup();
    ElMessage.error("无法打开打印预览，请检查浏览器打印权限");
  }
}

function optionalNumber(value: unknown) {
  return value === null || value === undefined
    ? "—"
    : formatNumber(value as any);
}

function procurementLineAmount(
  line: PlanDetail["procurement_snapshot"][number]
) {
  return formatNumber(procurementLineAmountValue(line));
}

function procurementLineAmountValue(line: ProcurementLine) {
  const kilograms = toNumber(line.planned_purchase_jin) / 2;
  const pricePerKg = toNumber(line.unit_price_per_kg);
  const packageWeight = toNumber(line.stock_unit_to_kg);
  if (!line.is_whole_package_purchase || packageWeight <= 0) return kilograms * pricePerKg;
  const pricePerPackage = line.unit_price_per_stock_unit != null && savedPackagePrices.get(line) === pricePerKg
    ? toNumber(line.unit_price_per_stock_unit)
    : Math.round((pricePerKg * packageWeight + Number.EPSILON) * 100) / 100;
  return kilograms / packageWeight * pricePerPackage;
}

const procurementBasisColumns = [
  { key: "gross_requirement_kg", label: "含损耗需求（kg）" },
  { key: "available_stock_kg", label: "可用库存（kg）" },
  { key: "in_transit_kg", label: "在途量（kg）" }
] as const;

function procurementBasisValue(row: unknown, key: typeof procurementBasisColumns[number]["key"]) {
  const line = (row ?? {}) as Partial<PlanDetail["procurement_snapshot"][number]>;
  const value = line[key];
  return value == null || value === "" || !Number.isFinite(Number(value)) ? "—" : formatNumber(value, 3);
}

function procurementReason(row: unknown): { label: string; type: "info" | "success" | "warning" } {
  const line = (row ?? {}) as Partial<PlanDetail["procurement_snapshot"][number]>;
  const values = [line.gross_requirement_kg, line.available_stock_kg, line.in_transit_kg, line.suggested_purchase_jin];
  if (values.some(value => value == null || value === "" || !Number.isFinite(Number(value))) || Number(line.gross_requirement_kg) < 0 || Number(line.suggested_purchase_jin) < 0) {
    return { label: "测算依据不完整，请核对", type: "warning" };
  }
  if (Number(line.suggested_purchase_jin) > 0) return { label: "需补买", type: "warning" };
  // Snapshot quantities are in kg with three decimals; compare integer grams.
  const [required, stock, transit] = values.slice(0, 3).map(value => Math.round(Number(value) * 1000));
  if (required === 0) return { label: "无需求，无需补买", type: "info" };
  if (stock >= required) return { label: "库存足够，无需补买", type: "success" };
  if (stock + transit >= required) return { label: "库存及在途足够，无需补买", type: "info" };
  return { label: "需求与抵扣量待核对", type: "warning" };
}

function procurementTotal(field: string, optional = false, digits = 2) {
  const lines = currentPlan.value?.procurement_snapshot ?? [];
  if (
    optional &&
    !lines.some(
      line =>
        (line as any)[field] !== null && (line as any)[field] !== undefined
    )
  )
    return "—";
  return formatNumber(
    lines.reduce((sum, line) => sum + toNumber((line as any)[field]), 0), digits
  );
}

const procurementAmountTotal = computed(() =>
  formatNumber(
    (currentPlan.value?.procurement_snapshot ?? []).reduce(
      (sum, line) => sum + procurementLineAmountValue(line),
      0
    )
  )
);

function purchaseSummary({ columns, data }: any) {
  return columns.map((column: any) => {
    if (column.type === "selection") return "";
    if (column.property === "food_category") return "合计";
    const key = column.property;
    if (["gross_requirement_kg", "available_stock_kg", "in_transit_kg", "suggested_purchase_jin", "planned_purchase_jin", "inbound_jin"].includes(key))
      return formatNumber(
        data.reduce((sum, row) => sum + toNumber(row[key]), 0), key.endsWith("_kg") ? 3 : 2
      );
    if (key === "actual_purchase_jin") {
      const hasActual = data.some(
        row =>
          row.actual_purchase_jin !== null &&
          row.actual_purchase_jin !== undefined
      );
      return hasActual
        ? formatNumber(
            data.reduce(
              (sum, row) => sum + toNumber(row.actual_purchase_jin),
              0
            )
          )
        : "";
    }
    if (key === "estimated_amount")
      return formatMoney(
        data.reduce(
          (sum, row) => sum + procurementLineAmountValue(row),
          0
        )
      );
    return "";
  });
}

onMounted(async () => {
  await loadOptions();
  if (activeTab.value === "plans") await loadPlans();
  else onTabChange(activeTab.value);
  await resumePlanningTask();
});
async function resumePlanningTask() {
  let saved: {id: string; kind: "generate" | "optimize"; planId?: string; dates?: string[]};
  try {
    const raw = sessionStorage.getItem(taskStorageKey);
    if (!raw) return;
    saved = JSON.parse(raw);
    if (typeof saved?.id !== "string" || !["generate", "optimize"].includes(saved.kind)) {
      sessionStorage.removeItem(taskStorageKey);
      return;
    }
  } catch { return; }
  const queued = { id: saved.id, status_code: "queued" as const, progress: 0, message: "正在恢复计算任务", result: null };
  try {
    if (saved.kind === "generate") {
      generating.value = true;
      const plan = await waitForTask<PlanDetail>(queued, "generate");
      generateVisible.value = false;
      await loadPlans();
      await openPlan(plan.id);
      ElMessage.success("周期菜谱已生成");
    } else if (saved.planId) {
      nutritionOptimizingTarget.value = "all";
      const dates = Array.isArray(saved.dates) ? saved.dates.filter(value => typeof value === "string") : [];
      const preview = await waitForTask<NutritionOptimizeResult>(queued, "optimize", saved.planId, dates);
      generateVisible.value = false;
      await openPlan(saved.planId);
      nutritionOptimizeDates.value = dates;
      nutritionOptimizePreview.value = preview;
      nutritionOptimizeVisible.value = true;
    }
  } catch (error) {
    if (!planningAbort.signal.aborted) {
      const status = (error as { response?: { status?: number } })?.response?.status;
      if (status === 401 || status === 403 || status === 404) {
        try { sessionStorage.removeItem(taskStorageKey); } catch { /* Storage may be disabled. */ }
      }
      ElMessage.error(getHttpErrorMessage(error, "任务进度恢复失败，请刷新计划列表核对结果"));
    }
  } finally {
    generating.value = false;
    nutritionOptimizingTarget.value = undefined;
  }
}
function searchList() {
  recipeQuery.page = 1;
  return loadRecipes();
}

function resetList() {
  Object.assign(recipeQuery, {
    keyword: "",
    slot_type: "",
    confirmed: undefined
  });
  return searchList();
}

function searchList1() {
  ingredientQuery.page = 1;
  return loadIngredients();
}

function resetList1() {
  ingredientQuery.keyword = "";
  return searchList1();
}
</script>

<style scoped lang="scss">
.planning-progress {
  position: fixed;
  top: 72px;
  right: 24px;
  z-index: 3000;
  width: min(360px, calc(100vw - 48px));
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  box-shadow: var(--el-box-shadow-light);
  strong { display: block; margin-bottom: 12px; }
  span { color: var(--el-text-color-secondary); font-size: 12px; }
}
.canteen-page {
  min-height: calc(100vh - 86px);
  padding: 18px;
  background: #f4f7fb;
}

.hero-card {
  display: flex;
  gap: 24px;
  justify-content: space-between;
  padding: 28px 32px;
  margin-bottom: 16px;
  color: #fff;
  background: linear-gradient(125deg, #163f59, #1e705f 70%, #72a95b);
  border-radius: 16px;
  box-shadow: 0 12px 28px rgb(22 63 89 / 18%);
}

.eyebrow {
  margin: 0 0 6px;
  font-weight: 700;
  color: #b9eee0;
  letter-spacing: 1px;
}

h1 {
  margin: 0;
  font-size: 30px;
}

.subtitle {
  max-width: 760px;
  margin: 10px 0 0;
  line-height: 1.7;
  color: rgb(255 255 255 / 82%);
}

.standard-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: flex-end;
  justify-content: center;
  min-width: 190px;
}

.standard-box span {
  font-weight: 700;
}

.standard-box small {
  color: rgb(255 255 255 / 70%);
}

.workspace-card {
  padding: 8px 20px 20px;
  background: #fff;
  border-radius: 14px;
  box-shadow: 0 5px 20px rgb(31 67 89 / 7%);
}

.toolbar,
.filters,
.detail-actions,
.table-actions,
.toolbar-actions,
.import-actions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.toolbar {
  flex-wrap: wrap;
  justify-content: space-between;
  margin: 10px 0 16px;
}

.toolbar-actions,
.filters {
  flex-wrap: wrap;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.muted {
  color: #8a96a3;
}

.section-alert {
  margin-bottom: 16px;
}

:deep(.ingredient-analysis-dialog) {
  display: flex;
  flex-direction: column;
  height: min(680px, calc(100dvh - 32px));

  .el-dialog__header,
  .el-dialog__footer {
    flex: none;
  }

  .el-dialog__body {
    display: grid;
    flex: 1;
    grid-template-rows: minmax(0, 1fr) auto;
    min-height: 0;
  }
}

.ingredient-analysis-status,
.ingredient-analysis-footer {
  display: flex;
  align-items: center;
  gap: 8px;
}

.ingredient-analysis-footer {
  button {
    margin-inline-start: auto;
  }
}

.ingredient-analysis-note,
.ingredient-analysis-footer small {
  color: var(--el-text-color-secondary);
}

.ingredient-analysis-note {
  display: block;
  margin-top: 2px;
}

.ingredient-analysis-spinner {
  flex: none;
  width: 12px;
  height: 12px;
  border: 2px solid var(--el-color-primary);
  border-inline-end-color: transparent;
  border-radius: 50%;
  animation: ingredient-analysis-spin 1s linear infinite;
}

@keyframes ingredient-analysis-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .ingredient-analysis-spinner {
    animation: none;
  }
}

:deep(.ingredient-dialog) {
  display: flex;
  flex-direction: column;
  max-width: calc(100vw - 32px);
  max-height: 90dvh;
  padding: 0;
  overflow: hidden;
  border-radius: 10px;

  .el-dialog__header,
  .el-dialog__footer {
    flex-shrink: 0;
  }

  .el-dialog__header {
    padding: 16px 24px;
    margin: 0;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }

  .el-dialog__title {
    font-weight: 600;
  }

  .el-dialog__headerbtn {
    top: 8px;
    right: 10px;
  }

  .el-dialog__body {
    flex: 1 1 auto;
    min-height: 0;
    padding: 20px 24px;
    overflow-y: auto;
  }

  .el-dialog__footer {
    padding: 12px 24px;
    border-top: 1px solid var(--el-border-color-lighter);
  }

  .erp-form-actions {
    margin-top: 0;
  }
}

.ingredient-form {
  display: grid;
  gap: 16px;

  :deep(.el-form-item) {
    min-width: 0;
    margin-bottom: 0;
  }

  :deep(.el-form-item__label) {
    height: auto;
    margin-bottom: 4px;
    line-height: 20px;
  }

  :deep(.el-input-number),
  :deep(.el-select) {
    width: 100%;
    min-width: 0;
  }

  :deep(.el-input-number .el-input__inner) {
    text-align: left;
  }
}

.ingredient-material {
  display: grid;
  gap: 10px;
  padding: 12px 16px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.ingredient-identity,
.ingredient-review-source {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: baseline;
  min-width: 0;
  font-size: 13px;
  line-height: 20px;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;

  strong {
    font-size: 16px;
    font-weight: 600;
    color: var(--el-text-color-primary);
  }

  small {
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }
}

.ingredient-current-source {
  min-width: 0;
}

.ingredient-review-source {
  align-items: center;
}

.ingredient-panels {
  display: grid;
  grid-template-columns: minmax(0, 5fr) minmax(0, 7fr);
  gap: 16px;
}

.ingredient-section {
  min-width: 0;
  padding: 14px 16px 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.ingredient-section__heading {
  margin-bottom: 12px;

  h3 {
    margin: 0;
    font-size: 14px;
    font-weight: 600;
    line-height: 22px;
    color: var(--el-text-color-primary);
  }

  p {
    margin: 2px 0 0;
  }
}

.ingredient-section__heading p,
.ingredient-section__note {
  font-size: 12px;
  line-height: 18px;
  color: var(--el-text-color-secondary);
}

.ingredient-section__note {
  margin: 10px 0 0;
}

.ingredient-grid {
  display: grid;
  gap: 10px 14px;
}

.ingredient-grid--two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.ingredient-grid--nutrition {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.ingredient-evidence {
  display: grid;
  justify-items: start;
  gap: 2px;
  margin-top: 4px;
  width: 100%;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 16px;
  overflow-wrap: anywhere;

  &:empty {
    display: none;
  }

  :deep(.el-link) {
    font-size: inherit;
    max-width: 100%;
  }
}

.ingredient-evidence__issue {
  color: var(--el-color-warning-dark-2);
}

.ingredient-analysis-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;

  > .el-button + .el-button {
    margin-left: 0;
  }

}

.ingredient-analysis-progress {
  display: grid;
  gap: 6px;
}

.ingredient-analysis-progress__status {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.ingredient-search-diagnostics {
  font-size: 13px;
  color: var(--el-text-color-secondary);

  summary {
    cursor: pointer;
  }

  ul {
    margin: 6px 0 0;
    padding-inline-start: 20px;
  }
}

.ingredient-source-tools {
  margin-top: 10px;
}

.ingredient-source-entry {
  margin-top: 12px;
}

.ingredient-candidate-scroll {
  overflow-x: auto;
}

.ingredient-candidate-comparison {
  padding: 0;
}

.ingredient-candidate-table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
  font-size: 13px;

  th,
  td {
    padding: 5px 8px;
    text-align: left;
    vertical-align: middle;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }

  thead th {
    background: var(--el-fill-color-light);
    white-space: nowrap;
  }

  tbody th {
    min-width: 110px;
  }

  tbody:last-child tr:last-child td,
  tbody:last-child tr:last-child th {
    border-bottom: 0;
  }
}

.ingredient-candidate-current {
  background: var(--el-color-primary-light-9);
}

.ingredient-candidate-actions {
  display: grid;
  grid-template-columns: 5em max-content;
  align-items: center;
  justify-items: start;
  gap: 8px;
  white-space: nowrap;

  :deep(.el-button + .el-button) {
    margin-inline-start: 0;
  }
}

.ingredient-candidate-detail {
  max-height: min(260px, 42vh);
  overflow: auto;
  overflow-wrap: anywhere;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.6;

  p,
  ul {
    margin: 0 0 4px;
  }

  p {
    color: var(--el-color-warning-dark-2);
  }

  ul {
    padding-inline-start: 22px;
  }

  > :last-child {
    margin-bottom: 0;
  }

  .ingredient-candidate-origin {
    color: var(--el-text-color-secondary);
  }
}

@media (width <= 800px) {
  .ingredient-panels {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (width <= 560px) {
  .ingredient-grid--nutrition {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 480px) {
  :deep(.ingredient-dialog) {
    .el-dialog__header,
    .el-dialog__body {
      padding: 14px;
    }

    .el-dialog__footer {
      padding: 12px 14px;
    }
  }

  .ingredient-section {
    padding: 12px;
  }
}

@media (width <= 400px) {
  .ingredient-grid--two {
    grid-template-columns: minmax(0, 1fr);
  }
}

.formula-tag {
  margin: 2px 5px 2px 0;
}

.count-grid {
  display: grid;
  grid-template-columns: 160px 45px 160px 45px;
  gap: 8px;
  align-items: center;
}

.weekend-check,
.unit-tip {
  margin-left: 14px;
  color: #6d7884;
}

.import-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 13px 16px;
  background: #f7fafb;
  border: 1px dashed #b7c5cf;
  border-radius: 10px;
}

.import-box p {
  margin: 4px 0 0;
  line-height: 1.5;
  color: #7a8792;
}

.form-grid {
  display: grid;
  gap: 0 16px;
}

.headcount-editor {
  width: 100%;
}

.ratio-editor {
  width: 100%;
}

.ratio-editor__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  color: #6f7d87;
}

.ratio-unit {
  margin-left: 5px;
  color: #6f7d87;
}

.headcount-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  color: #6f7d87;
}

.form-grid.three {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.formula-editor {
  width: 100%;
}

.formula-line {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}

.drawer-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding-right: 16px;
}

.drawer-title div {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.drawer-title strong {
  font-size: 20px;
  color: #19384c;
}

.drawer-title span {
  font-size: 13px;
  color: #82909a;
}

.drawer-title .drawer-status-tags {
  display: flex;
  flex-direction: row;
  gap: 8px;
  align-items: center;
}

.plan-detail {
  padding: 0 6px 30px;
}

.detail-actions {
  justify-content: flex-end;
  margin-bottom: 16px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
  margin-bottom: 16px;
}

.metric-grid article {
  padding: 18px;
  background: linear-gradient(145deg, #fff, #f7fafb);
  border: 1px solid #e3eaee;
  border-radius: 12px;
}

.metric-grid span {
  display: block;
  margin-bottom: 8px;
  color: #7d8992;
}

.metric-grid strong {
  font-size: 22px;
  color: #1d4052;
}

.metric-grid .success {
  font-size: 18px;
  color: #2f8a5b;
}

.metric-grid .warning {
  font-size: 18px;
  color: #d58a16;
}

.metric-grid .danger {
  color: #d84a4a;
}

.weekly-menu-print {
  width: 100%;
  padding: 4px 0 12px;
  overflow-x: auto;
}

.weekly-menu-sheet {
  width: 100%;
  min-width: 760px;
  padding: 18px 0 0;
  margin: 0 0 20px;
  color: #1f2933;
}

.weekly-menu-sheet:last-of-type {
  margin-bottom: 0;
}

.weekly-menu-header {
  text-align: center;
}

.weekly-menu-header h2 {
  margin: 0;
  font-family: SimSun, "Songti SC", serif;
  font-size: 28px;
  font-weight: 500;
  letter-spacing: 1px;
}

.weekly-menu-header p {
  position: relative;
  min-height: 24px;
  margin: 8px 0 10px;
  font-size: 17px;
  letter-spacing: 1px;
}

.page-number {
  position: absolute;
  right: 0;
  bottom: 1px;
  font-size: 12px;
  color: #6f7d87;
  letter-spacing: 0;
}

.weekly-menu-table {
  width: 100%;
  margin-top: -1px;
  font-family: SimSun, "Songti SC", serif;
  table-layout: fixed;
  border-collapse: collapse;
}

.weekly-menu-table th,
.weekly-menu-table td {
  height: 30px;
  padding: 4px 6px;
  font-size: 15px;
  line-height: 1.25;
  text-align: center;
  overflow-wrap: anywhere;
  border: 1px solid #38434b;
}

.weekly-menu-table th {
  font-weight: 500;
  background: #f7f8f9;
}

.weekly-menu-table .meal-title-row th {
  height: 34px;
  font-size: 19px;
  font-weight: 700;
  background: #fff;
}

.menu-category-column {
  width: 72px;
}

.weekly-menu-table .menu-category-cell {
  font-weight: 500;
  white-space: nowrap;
  background: #fafafa;
}

.weekly-menu-footer {
  margin-top: 10px;
  font-family: SimSun, "Songti SC", serif;
  font-size: 16px;
  text-align: center;
  letter-spacing: 1px;
}

.table-actions span {
  color: #7d8992;
}

.table-actions {
  justify-content: space-between;
  margin-bottom: 12px;
}

.purchase-plan-table {
  width: 100%;
}

.purchase-plan-table :deep(.el-table__header .cell) {
  white-space: nowrap;
  word-break: normal;
}

.purchase-suggestion {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: flex-end;
}

.purchase-number-input {
  width: 100%;
}

.standard-note {
  line-height: 1.7;
  color: #73818c;
}

.nutrition-issues {
  color: #d58a16;
}

.optimize-metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin: 16px 0;
}

.optimize-metrics div {
  padding: 12px;
  background: #f7f9fb;
  border: 1px solid #e3eaee;
  border-radius: 8px;
}

.optimize-metrics span {
  display: block;
  margin-bottom: 6px;
  color: #7d8992;
}

.optimize-metrics strong {
  color: #21485b;
}

.nutrition-optimize-diagnostics {
  margin-top: 12px;
}

.menu-adjust-alert + .menu-adjust-alert {
  margin-top: 10px;
}

.menu-adjust-meal {
  margin-top: 18px;
}

.ratio-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 18px;
  padding: 9px 12px;
  color: #687985;
  background: #f7f9fb;
  border: 1px solid #e7edf1;
  border-top: 0;
}

.print-only {
  display: none;
}

.tab-print-actions {
  display: flex;
  justify-content: flex-end;
  padding: 0 0 12px;
}

.purchase-toolbar {
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 20px;
}

.purchase-toolbar :deep(.el-button) {
  margin-left: 0;
}

.signature-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 20px;
  padding: 28px 6px 4px;
  color: #4f5f69;
}

@media (width <= 1000px) {
  .hero-card {
    flex-direction: column;
  }

  .standard-box {
    align-items: flex-start;
  }

  .metric-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .optimize-metrics {
    grid-template-columns: repeat(2, 1fr);
  }

  .form-grid.three {
    grid-template-columns: 1fr;
  }
}

@media print {
  @page {
    size: a4 portrait;
    margin: 8mm;
  }

  :global(body.tab-print-document *) {
    visibility: hidden !important;
  }

  .active-print-area,
  .active-print-area * {
    visibility: visible !important;
  }

  .active-print-area {
    position: absolute;
    inset: 0;
    width: 100%;
    padding: 0;
    overflow: visible;
    background: #fff;
  }

  #print-purchase-plan,
  #print-nutrition-analysis {
    page: data-print;
  }

  @page data-print {
    size: a4 landscape;
    margin: 8mm;
  }

  .screen-only {
    display: none !important;
  }

  .print-only {
    display: block;
  }

  table.print-only {
    display: table;
  }

  .tab-print-header {
    margin-bottom: 4mm;
    text-align: center;
  }

  .tab-print-header h2 {
    margin: 0;
    font-family: SimSun, "Songti SC", serif;
    font-size: 18pt;
    font-weight: 500;
  }

  .tab-print-header p {
    margin: 2mm 0 0;
    font-size: 10pt;
  }

  .business-print-table {
    width: 100%;
    font-family: SimSun, "Songti SC", serif;
    table-layout: fixed;
    border-collapse: collapse;
  }

  .business-print-table th,
  .business-print-table td {
    padding: 1.2mm 1mm;
    font-size: 8.5pt;
    line-height: 1.2;
    text-align: center;
    overflow-wrap: anywhere;
    border: 1px solid #000;
  }

  .business-print-table th {
    font-weight: 600;
  }

  .business-print-table thead {
    display: table-header-group;
  }

  .business-print-table tr {
    break-inside: avoid;
  }

  .business-print-table tfoot th,
  .business-print-table tfoot td {
    font-weight: 600;
  }

  .nutrition-print-table th:nth-child(3),
  .nutrition-print-table td:nth-child(3) {
    width: 17%;
  }

  .weekly-menu-sheet {
    width: auto;
    min-width: 0;
    padding: 0;
    margin: 0;
    color: #000;
    print-color-adjust: exact;
    break-after: page;
  }

  .weekly-menu-sheet:last-of-type {
    break-after: auto;
  }

  .weekly-menu-header h2 {
    font-size: 18pt;
  }

  .weekly-menu-header p {
    min-height: 5mm;
    margin: 2mm 0;
    font-size: 11pt;
  }

  .weekly-menu-table th,
  .weekly-menu-table td {
    height: 5.6mm;
    padding: 0.5mm 1mm;
    font-size: 9.5pt;
    line-height: 1.15;
    border-color: #000;
  }

  .weekly-menu-table .meal-title-row th {
    height: 6mm;
    font-size: 12pt;
  }

  .menu-category-column {
    width: 15mm;
  }

  .weekly-menu-footer {
    margin-top: 2mm;
    font-size: 10.5pt;
  }

  .signature-row {
    grid-template-columns: repeat(3, minmax(0, 1fr)) max-content;
    gap: 6mm;
    padding: 7mm 1mm 0;
    font-size: 10pt;
    color: #000;
    break-inside: avoid;
  }

  .signature-row > span:last-child {
    white-space: nowrap;
  }

  #print-daily-menu .signature-row {
    grid-template-columns: repeat(4, max-content);
    gap: 3mm;
    justify-content: space-between;
  }

  #print-daily-menu .signature-row > span {
    white-space: nowrap;
  }

  .no-print {
    display: none !important;
  }
}
</style>
