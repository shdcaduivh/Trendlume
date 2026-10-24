from __future__ import annotations

from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ValidationException
from src.models.drama import DramaCharacterModel, DramaLocationModel, DramaPropModel
from src.models.drama_asset_candidate import DramaAssetCandidateModel
from src.models.drama_season import DramaSeasonPlanModel
from src.services.provider_manager import ProviderManager


class ExtractedDramaAsset(BaseModel):
    kind: str = Field(pattern="^(character|location|prop)$")
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1)
    episode_numbers: list[int] = Field(min_length=1)
    evidence: list[str] = Field(min_length=1)
    identity_anchor: str = Field(default="", max_length=500)
    age_stage: str = Field(default="", max_length=160)
    continuity_notes: str = Field(default="", max_length=2_000)
    wardrobe_notes: str = Field(default="", max_length=2_000)


class ExtractedDramaAssets(BaseModel):
    assets: list[ExtractedDramaAsset]


class GeneratedDramaResourceDraft(BaseModel):
    description: str = Field(min_length=1, max_length=4_000)
    continuity_notes: str = Field(default="", max_length=2_000)
    wardrobe_notes: str = Field(default="", max_length=2_000)
    voice_delivery: str = Field(default="", max_length=500)


class DramaAssetExtractionService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def extract(self, plan: DramaSeasonPlanModel) -> list[DramaAssetCandidateModel]:
        episodes = [episode for episode in plan.episodes if episode.status == "approved"]
        if not episodes:
            raise ValidationException("请先确认至少一集剧本后再提取连续性资产。")
        provider = await ProviderManager(self.session).get_llm()
        source = "\n".join(f"第{e.episode_number}集：{e.script_text}" for e in episodes)
        result = await provider.generate_structured(
            "从下列已确认短剧剧本提取人物、地点和关键道具，生成供人工审核的连续性资产候选。\n"
            "必须覆盖所有反复出现或推动情节的人物、多场地与关键道具，但不要把一次性泛称、无视觉意义的背景物当作资产。\n"
            "人物连续性规则：同一角色、同一年龄阶段只创建一个候选，跨集必须使用同一 name 和 identity_anchor；"
            "description 要固定脸型、发型、肤色、体态、显著服饰和气质，continuity_notes 要写明不可漂移的外观规则。"
            "除非剧本明确出现年龄跳跃、变装身份或不同年代，不得为了不同场景/情绪/镜头创建同一人物的多个版本。"
            "如果确有明确年龄阶段变化，名称必须为“角色名（年龄阶段）”，并填写 age_stage；否则 age_stage 为空。"
            "地点和道具也要通过 description 与 continuity_notes 锁定空间布局、材质、损耗和状态变化。"
            "wardrobe_notes 仅人物填写。所有字段只是草稿，必须保留给人工修改。\n"
            + source,
            ExtractedDramaAssets,
            system_prompt="你是短剧连续性总监。只返回结构化连续性资产候选，绝不覆盖已审批资源。",
        )
        rows = []
        models = {
            "character": DramaCharacterModel,
            "location": DramaLocationModel,
            "prop": DramaPropModel,
        }
        for item in result.assets:
            name = item.name.strip()
            normalized = name.casefold()
            candidate = await self.session.scalar(
                select(DramaAssetCandidateModel).where(
                    DramaAssetCandidateModel.season_plan_id == plan.id,
                    DramaAssetCandidateModel.kind == item.kind,
                    DramaAssetCandidateModel.normalized_name == normalized,
                )
            )
            existing = await self.session.scalar(
                select(models[item.kind]).where(
                    models[item.kind].project_id == plan.project_id, models[item.kind].name == name
                )
            )
            if candidate is None:
                candidate = DramaAssetCandidateModel(
                    id=f"asset_candidate_{uuid4().hex[:12]}",
                    season_plan_id=plan.id,
                    kind=item.kind,
                    name=name,
                    normalized_name=normalized,
                )
                self.session.add(candidate)
            candidate.description, candidate.episode_numbers, candidate.evidence = (
                item.description,
                sorted(set(item.episode_numbers)),
                item.evidence,
            )
            candidate.details = {
                "identity_anchor": item.identity_anchor,
                "age_stage": item.age_stage,
                "continuity_notes": item.continuity_notes,
                "wardrobe_notes": item.wardrobe_notes,
            }
            if existing and existing.approval_status == "approved":
                candidate.status, candidate.linked_resource_id = "protected", existing.id
            elif existing:
                # A human may already have saved a matching resource.  Do not
                # overwrite it during extraction; leave it pending its normal
                # review and approval flow.
                candidate.status, candidate.linked_resource_id = "pending_approval", existing.id
            else:
                candidate.status, candidate.linked_resource_id = "draft", None
            rows.append(candidate)
        await self.session.commit()
        return rows

    async def save_candidate_as_pending_resource(
        self, plan: DramaSeasonPlanModel, candidate: DramaAssetCandidateModel
    ) -> DramaAssetCandidateModel:
        """Persist one reviewed candidate without altering an approved asset.

        Extraction is deliberately non-mutating for the continuity library.  A
        user must explicitly take this step, after which the normal resource
        editor and approval gate own the resource lifecycle.
        """
        if candidate.status == "protected":
            raise ValidationException("该候选已关联已审批资源，不能覆盖。")
        models = {
            "character": DramaCharacterModel,
            "location": DramaLocationModel,
            "prop": DramaPropModel,
        }
        if candidate.kind not in models:
            raise ValidationException("不支持的连续性资源类型。")
        existing = None
        if candidate.linked_resource_id:
            existing = await self.session.get(models[candidate.kind], candidate.linked_resource_id)
        if existing is None:
            details = candidate.details or {}
            resource_id = f"{candidate.kind}_{uuid4().hex[:12]}"
            if candidate.kind == "character":
                existing = DramaCharacterModel(
                    id=resource_id,
                    project_id=plan.project_id,
                    name=candidate.name,
                    description=candidate.description,
                    appearance_rules={
                        "identity_anchor": details.get("identity_anchor", ""),
                        "age_stage": details.get("age_stage", ""),
                        "notes": details.get("continuity_notes", ""),
                    },
                    wardrobe_rules={"notes": details.get("wardrobe_notes", "")},
                    approval_status="draft",
                )
            elif candidate.kind == "location":
                existing = DramaLocationModel(
                    id=resource_id,
                    project_id=plan.project_id,
                    name=candidate.name,
                    visual_description=candidate.description,
                    continuity_data={"notes": details.get("continuity_notes", "")},
                    approval_status="draft",
                )
            else:
                existing = DramaPropModel(
                    id=resource_id,
                    project_id=plan.project_id,
                    name=candidate.name,
                    description=candidate.description,
                    continuity_data={"notes": details.get("continuity_notes", "")},
                    approval_status="draft",
                )
            self.session.add(existing)
            candidate.linked_resource_id = resource_id
        if existing.approval_status == "approved":
            candidate.status = "protected"
        else:
            candidate.status = "pending_approval"
        await self.session.commit()
        await self.session.refresh(candidate)
        return candidate

    async def draft_resource(
        self, *, kind: str, name: str, existing_description: str = ""
    ) -> GeneratedDramaResourceDraft:
        """Create an editable resource draft without creating or overwriting a record."""
        labels = {"character": "人物", "location": "地点", "prop": "道具"}
        if kind not in labels:
            raise ValidationException("不支持的连续性资源类型。")
        provider = await ProviderManager(self.session).get_llm()
        prompt = (
            f"为短剧连续性资料库生成一份{labels[kind]}草稿。\n"
            f"名称：{name.strip()}\n"
            f"已有设定：{existing_description.strip() or '无'}\n"
            "生成内容必须具体、可见、方便跨镜头保持一致；不要编造剧情主线、版权角色或参考图。"
            "description 写识别特征、质感与叙事用途；continuity_notes 写不可漂移的状态、位置或时间变化约束。"
            "人物必须锁定同一年龄阶段的脸型、五官、发型、体态和显著特征，不能因场景或情绪而改变长相；"
            "仅当类型是人物时填写 wardrobe_notes（常服与不可变化配饰）和 voice_delivery（声线气质描述），"
            "地点与道具的这两个字段留空。返回结构化数据。"
        )
        return await provider.generate_structured(
            prompt,
            GeneratedDramaResourceDraft,
            system_prompt="你是短剧连续性总监。输出应作为人工可编辑草稿，而非最终审批结论。",
        )
